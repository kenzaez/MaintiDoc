"""Appels au modele vision-langage (LangChain) avec sortie structuree et budget.

Le modele est joint par une API compatible OpenAI. Le meme code fonctionne donc avec :
- Transformers sur GPU distant (commande "transformers serve", Qwen2.5-VL-7B-Instruct) ;
- vLLM ; Ollama en local (repli sans GPU).
Seules les variables VLM_URL, VLM_MODELE et VLM_CLE changent (.env).
"""

import base64
import io
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import TypeVar

import yaml
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from openai import LengthFinishReasonError
from PIL import Image, ImageOps
from pydantic import BaseModel, ValidationError

from src.config import RACINE, VLM_CLE, VLM_MODELE, VLM_URL
from src.generation.prompts import Prompt, charger

T = TypeVar("T", bound=BaseModel)
COTE_MAX_IMAGE = int(os.getenv("VLM_COTE_IMAGE", "896"))  # pixels : limite les tokens visuels de Qwen2.5-VL (28 x 28 px par token)


class ErreurModele(Exception):
    """Le modele ne repond pas."""


class SortieNonConforme(Exception):
    """La sortie du modele ne respecte pas le schema, meme apres une relance."""


class BudgetDepasse(Exception):
    """Nombre d'appels ou temps maximal atteint."""


@dataclass
class Budget:
    """Limites par demande, appliquees AVANT chaque appel (jamais confiees au modele)."""

    appels_modele_max: int = 6
    appels_mcp_max: int = 3
    secondes_max: float = 60.0
    appels_modele: int = 0
    appels_mcp: int = 0
    secondes_deja: float = 0.0  # temps des etapes precedentes (hors attente humaine)
    _debut: float = field(default_factory=time.monotonic)

    @classmethod
    def depuis_config(cls, **remplacements) -> "Budget":
        limites = yaml.safe_load((RACINE / "config" / "budgets.yaml").read_text(encoding="utf-8"))
        return cls(**{**limites, **remplacements})

    def ecoule(self) -> float:
        return self.secondes_deja + time.monotonic() - self._debut

    def restant(self) -> float:
        return self.secondes_max - self.ecoule()

    def _verifier_temps(self) -> None:
        if self.restant() <= 0:
            raise BudgetDepasse(f"temps maximal atteint ({self.secondes_max:.0f} s)")

    def consommer_modele(self) -> None:
        self._verifier_temps()
        if self.appels_modele >= self.appels_modele_max:
            raise BudgetDepasse(f"{self.appels_modele_max} appels au modele maximum")
        self.appels_modele += 1

    def consommer_mcp(self) -> None:
        self._verifier_temps()
        if self.appels_mcp >= self.appels_mcp_max:
            raise BudgetDepasse(f"{self.appels_mcp_max} appels MCP maximum")
        self.appels_mcp += 1


def modele_par_defaut() -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    # max_retries=0 : une relance cachee fausserait le budget d'appels.
    return ChatOpenAI(base_url=VLM_URL, api_key=VLM_CLE, model=VLM_MODELE, temperature=0, seed=0, max_retries=0)


def image_en_url(image: Image.Image) -> str:
    """Redimensionne et re-encode l'image (supprime aussi les metadonnees EXIF)."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((COTE_MAX_IMAGE, COTE_MAX_IMAGE))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode()


def extraire_json(texte: str) -> str:
    """Retire un eventuel bloc ```json ... ``` ou du texte autour de l'objet."""
    m = re.search(r"\{.*\}", texte, re.DOTALL)
    return m.group(0) if m else texte


class Generateur:
    """Execute un prompt versionne et renvoie un objet Pydantic valide."""

    def __init__(self, budget: Budget, modele: BaseChatModel | None = None):
        self.budget = budget
        self.modele = modele or modele_par_defaut()
        self.prompts_utilises: list[str] = []
        self.tokens = {"entree": 0, "sortie": 0}
        self.relances = 0

    def _appeler(self, messages: list, prompt: Prompt, schema: type[BaseModel]) -> str:
        self.budget.consommer_modele()
        options = dict(
            max_tokens=prompt.max_tokens,
            timeout=max(1.0, self.budget.restant()),
            response_format={"type": "json_schema",
                             "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}},
        )
        try:
            rep: AIMessage = self.modele.invoke(messages, **options)
        except LengthFinishReasonError as e:
            # Sortie coupee (texte repete en boucle) : traitee comme non conforme, donc relancee une fois.
            return e.completion.choices[0].message.content or ""
        except Exception as e:
            if self.budget.restant() <= 0:
                raise BudgetDepasse(f"temps maximal atteint ({self.budget.secondes_max:.0f} s)") from e
            # Le type suffit : le message d'origine peut contenir l'adresse ou le contenu envoye.
            raise ErreurModele(f"modele injoignable ({type(e).__name__})") from e
        usage = rep.usage_metadata or {}
        self.tokens["entree"] += usage.get("input_tokens", 0)
        self.tokens["sortie"] += usage.get("output_tokens", 0)
        return rep.content if isinstance(rep.content, str) else rep.text

    def executer(self, nom_prompt: str, schema: type[T], images: list[Image.Image] | None = None,
                 **valeurs: str) -> T:
        prompt = charger(nom_prompt)
        self.prompts_utilises.append(prompt.reference)
        format_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        contenu: list[dict] = [{"type": "image_url", "image_url": {"url": image_en_url(i)}} for i in images or []]
        contenu.append({"type": "text", "text": prompt.remplir(**valeurs)})
        messages = [
            SystemMessage(f"{prompt.systeme}\n\nSchéma JSON de la réponse (aucun autre texte) :\n{format_json}"),
            HumanMessage(contenu if images else contenu[0]["text"]),
        ]
        texte = self._appeler(messages, prompt, schema)
        try:
            return schema.model_validate_json(extraire_json(texte))
        except ValidationError as e:
            erreurs = "; ".join(f"{'.'.join(map(str, x['loc']))} : {x['msg']}" for x in e.errors()[:5])

        # Une seule relance, avec l'erreur de validation, puis abandon.
        self.relances += 1
        messages += [AIMessage(texte), HumanMessage(f"JSON non conforme : {erreurs}. Renvoie le JSON corrigé.")]
        texte = self._appeler(messages, prompt, schema)
        try:
            return schema.model_validate_json(extraire_json(texte))
        except ValidationError as e:
            raise SortieNonConforme(f"{prompt.reference} : {e.error_count()} erreur(s) de schema") from e
