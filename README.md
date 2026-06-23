# 3CL_Method

Moteur de calcul thermique **3CL-DPE 2021** (arrêté du 31/03/2021, Annexe 1) pour
**pré-audit énergétique** (OPQIBI 1911), alimenté par le JSON d'une application d'audit terrain.

> Outil de **pré-audit conforme dans sa structure**, non opposable (non encore validé
> contre le jeu de données de certification officiel).

## Démarrage rapide

```bash
python3 moteur_3cl_complet.py audit.json        # étiquette DPE + scénarios (EP élec 2,3)
python3 moteur_3cl_complet.py audit.json 1.9    # variante coefficient EP élec 1,9
python3 test_moteur_3cl.py                       # 49 tests de conformité
```

```python
from moteur_3cl_complet import lancer_pipeline
res = lancer_pipeline("audit.json", coef_ep_elec=2.3, altitude_m=0)
```

## Contenu

| Fichier | Rôle |
|---|---|
| [`moteur_3cl_complet.py`](moteur_3cl_complet.py) | moteur de calcul 3CL (autonome, sans dépendance) |
| [`test_moteur_3cl.py`](test_moteur_3cl.py) | 49 tests de conformité (valeurs officielles figées) |
| [`MOTEUR_3CL.md`](MOTEUR_3CL.md) | documentation complète du moteur + conformité par bloc |
| [`APP_PY_MANQUANTS.md`](APP_PY_MANQUANTS.md) | données manquantes côté application d'audit |

## Conformité

Conforme aux formules et tables officielles : besoin de chauffage (facteur F, apports),
intermittence (§8), ECS (§11/§14), rendements (§12), SCOP PAC (§12.4.2), ponts thermiques
(§3.4), Ue plancher bas (§3.2.2), éclairage (§16.1), tables climatiques (§18.2/§18.3, ≤400
et 400-800 m). Détails et limites résiduelles dans [`MOTEUR_3CL.md`](MOTEUR_3CL.md).

## Données non versionnées

Pour des raisons de **confidentialité (RGPD)** et de taille, ne sont pas inclus dans ce dépôt
(voir `.gitignore`) : les exports d'audit `audit-*.json` (données client réelles),
l'arrêté officiel PDF, et le backend `app.py`.
