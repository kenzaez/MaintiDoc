# Conventions des elements indexes (livrable 2)

Ce document fixe comment le corpus est decoupe en **elements** recherchables.
Il sert de contrat entre l'ingestion (Kenza) et la recherche (Oumnia).
Le format exact est defini dans `src/schema.py` (classe `Element`).

## 1. Types d'elements

| `type_element` | Ce que c'est | Image associee | Exemple |
|---|---|---|---|
| `texte` | Un passage de texte (une section, ou une partie de section) | non | §4 « Maintenance preventive » de `manuel_bat_a01` |
| `tableau` | Un tableau detecte par `page.find_tables()` | oui (capture de la zone) | Tableau 3.1 des voyants |
| `figure` | Un schema vectoriel (`page.cluster_drawings()`) ou une image integree (`page.get_images()`) | oui | Figure 2.1, schema interne du pack |
| `page` | La page entiere | oui (rendu de la page) | Chaque page de chaque PDF |
| `photo` | Une image de `corpus/images/` | oui (le fichier lui-meme) | `photo_ecran_a_01.jpg` |

Pour un PDF scanne (`format = pdf_scanne`), seuls des elements `page` sont produits :
leur `contenu` est le texte OCR et `ocr = true`.

## 2. Nommage (`element_id`)

```
<document_id>_p<page>_<type>_<numero>     # texte, tableau, figure
<document_id>_p<page>_page                # page entiere
<document_id>_p1_photo                    # photo
```

- `numero` commence a 1 et suit l'ordre de lecture dans la page (haut vers bas).
- Exemples : `manuel_bat_a01_p3_texte_1`, `manuel_bat_a01_p3_tableau_1`,
  `manuel_bat_a01_p2_figure_1`, `manuel_bat_a01_p3_page`, `photo_ecran_a_01_p1_photo`.
- Les identifiants sont **stables** : relancer l'ingestion redonne les memes ids,
  ce qui garde `eval/questions_test.csv` valide.

## 3. Regles de decoupage

**Commun a tous les PDF**
- L'en-tete (titre du document, version) et le pied de page (equipement, « Page x / y »)
  repetes sur chaque page sont **retires** du contenu : ils sont deja dans les metadonnees.
- Le texte situe dans la zone d'un tableau ou d'une figure n'est pas repris dans les
  elements `texte` (pas de double indexation).

**Texte**
- Decoupage **selon la structure** : une section numerotee (« 1. », « 2. »…) = un passage.
- Si une section depasse ~300 mots, elle est coupee par paragraphes, avec une phrase
  de chevauchement entre deux passages.
- Le `contenu` est prefixe par le contexte : `<titre du document> — <titre de section>`.
- Justification : les pages du corpus sont courtes et organisees en sections numerotees ;
  une section tient presque toujours en un seul passage, coherent pour BGE-M3.

**Tableau**
- 1 tableau = 1 element, jamais decoupe.
- `contenu` = legende + tableau en Markdown (`tab.to_markdown()`).
- `bbox` = zone du tableau ; `image_path` = capture de cette zone.

**Figure**
- 1 figure = 1 element. Les zones de dessin qui recouvrent un tableau (bordures) ou
  qui font moins de 50 x 50 points sont ignorees.
- `contenu` = legende (« Figure x.y : … ») + etiquettes lues dans la zone.
- `image_path` = capture de la zone avec une marge de 30 points.

**Page**
- 1 element par page, `contenu` = texte complet de la page (ou texte OCR).
- Sert au VLM (semaine 3) et de filet de securite pour la recherche.

**Photo**
- 1 element par image, `page = 1`.
- `contenu` = colonne `elements_visuels` de l'inventaire (description de l'image).

## 4. Provenance des champs

| Champ | Source | Transformation |
|---|---|---|
| `element_id` | calcule | regle de la section 2 |
| `document_id` | `inventaire.csv` | tel quel |
| `version` | `inventaire.csv` | tel quel |
| `page` | PyMuPDF | `page.number + 1` |
| `type_element` | extraction | une des 5 valeurs |
| `contenu` | PyMuPDF / OCR / inventaire (photos) | texte nettoye |
| `titre_section` | PyMuPDF | dernier titre numerote rencontre |
| `legende` | PyMuPDF | ligne « Tableau x.y : … » / « Figure x.y : … » |
| `image_path` | extraction | cle MinIO : `pages/`, `figures/`, `tableaux/`, `photos/` |
| `bbox` | PyMuPDF | `[x0, y0, x1, y1]` en points |
| `equipement_id` | `inventaire.csv` | `"BAT-A-01 ; BAT-B-02"` -> `["BAT-A-01", "BAT-B-02"]` |
| `famille` | `inventaire.csv` | tel quel (`batteries` / `ecrans`) |
| `groupes_acces` | `inventaire.csv` (colonne `groupe_acces`) | separe sur `;` |
| `langue` | `inventaire.csv` | `fr` / `en` |
| `ocr` | extraction | `true` si `format = pdf_scanne` |

## 5. Utilisateurs et controle d'acces

Definis dans `config/utilisateurs.yaml` : `tech_bat_1` (techniciens_batteries),
`tech_ecr_1` (techniciens_ecrans), `resp_1` (responsables).
Un utilisateur voit un element si `groupes_acces` contient au moins un de ses groupes.
Le filtre est applique **dans la requete Qdrant**, avant la recherche.

## 6. Documents de depart (chaine complete sur 5 documents)

| document_id | Pourquoi |
|---|---|
| `manuel_bat_a01` | texte, tableaux et figures vectorielles |
| `proc_controle_charge_v1` | PDF scanne : OCR |
| `manuel_ecr_a01` | famille ecrans |
| `note_service_piegee_ecran` | reservee a `responsables` : test d'acces (et injection) |
| `photo_ecran_a_01` | partie image |

## 7. Exemple de reference

`tests/fixtures/manuel_bat_a01_p3_attendu.json` contient les 4 elements attendus pour la
page 3 de `manuel_bat_a01` (1 texte, 1 figure, 1 tableau, 1 page). `ingest.py` devra
produire ces elements.
