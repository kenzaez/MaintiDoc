"""Jetons signes (HMAC-SHA256) echanges avec le serveur MCP.

- jeton de session : dit au serveur QUI appelle. Le serveur relit ensuite ses droits.
- jeton d'approbation : prouve qu'UN utilisateur a approuve UN contenu exact. Emis uniquement par
  l'API quand l'utilisateur clique sur « Approuver » ; ni le modele ni un document ne peut le fabriquer.
"""

import base64
import binascii
import hashlib
import hmac
import json
import os
import time

from src import config  # noqa: F401  (charge .env)

DUREE_SESSION = 60  # secondes
DUREE_APPROBATION = 300


class JetonInvalide(Exception):
    pass


def _cle(usage: str) -> bytes:
    """Une cle derivee par usage : un jeton de session ne peut pas servir d'approbation."""
    secret = os.getenv("JETON_SECRET", "")
    if len(secret) < 32:  # refuse aussi la valeur d'exemple « a_definir »
        raise RuntimeError("JETON_SECRET absent ou trop court (32 caracteres minimum) : voir .env.example")
    return hmac.new(secret.encode(), usage.encode(), hashlib.sha256).digest()


def _signer(usage: str, donnees: dict, duree: int) -> str:
    charge = json.dumps({**donnees, "exp": int(time.time()) + duree}, sort_keys=True).encode()
    signature = hmac.new(_cle(usage), charge, hashlib.sha256).digest()
    return ".".join(base64.urlsafe_b64encode(p).decode() for p in (charge, signature))


def _lire(usage: str, jeton: str) -> dict:
    try:
        charge, signature = (base64.urlsafe_b64decode(p) for p in jeton.split("."))
    except (ValueError, binascii.Error, AttributeError):
        raise JetonInvalide("jeton absent ou mal forme") from None
    if not hmac.compare_digest(signature, hmac.new(_cle(usage), charge, hashlib.sha256).digest()):
        raise JetonInvalide("signature invalide")
    donnees = json.loads(charge)
    if donnees["exp"] < time.time():
        raise JetonInvalide("jeton expire")
    return donnees


def empreinte_ticket(equipment_id: str, title: str, description: str) -> str:
    """Le moindre caractere modifie change l'empreinte, donc invalide l'approbation."""
    return hashlib.sha256(json.dumps([equipment_id, title, description], ensure_ascii=False).encode()).hexdigest()


def jeton_session(utilisateur: str) -> str:
    return _signer("session", {"utilisateur": utilisateur}, DUREE_SESSION)


def lire_session(jeton: str) -> str:
    return _lire("session", jeton)["utilisateur"]


def jeton_approbation(utilisateur: str, empreinte: str, cle_idempotence: str) -> str:
    return _signer("approbation", {"utilisateur": utilisateur, "empreinte": empreinte, "cle": cle_idempotence},
                   DUREE_APPROBATION)


def verifier_approbation(jeton: str, utilisateur: str, equipment_id: str, title: str, description: str) -> str:
    """Renvoie la cle d'idempotence si le jeton approuve exactement ce contenu, pour cet utilisateur."""
    donnees = _lire("approbation", jeton)
    if donnees["utilisateur"] != utilisateur:
        raise JetonInvalide("approbation donnee par un autre utilisateur")
    if donnees["empreinte"] != empreinte_ticket(equipment_id, title, description):
        raise JetonInvalide("le contenu a change depuis l'approbation")
    return donnees["cle"]
