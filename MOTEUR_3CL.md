# Moteur 3CL-DPE 2021 — `moteur_3cl_complet.py`

Moteur de calcul thermique **3CL-DPE 2021** (arrêté du 31/03/2021, Annexe 1) pour
**pré-audit énergétique** (OPQIBI 1911), alimenté par le JSON exporté par l'application
d'audit terrain.

> **Statut : outil de pré-audit conforme dans sa structure, non opposable.**
> Le moteur applique les formules et tables officielles, mais n'a pas encore été validé
> contre le jeu de données de certification. Voir [Limites résiduelles](#limites-résiduelles).

---

## Sommaire
- [Utilisation](#utilisation)
- [Ce que fait le moteur](#ce-que-fait-le-moteur)
- [Conformité par bloc](#conformité-par-bloc-de-la-méthode)
- [Architecture](#architecture-du-fichier)
- [Format de sortie](#format-de-sortie)
- [Le coefficient d'énergie primaire (2,3 vs 1,9)](#le-coefficient-dénergie-primaire)
- [Limites résiduelles](#limites-résiduelles)
- [Tests](#tests)

---

## Utilisation

```python
from moteur_3cl_complet import lancer_pipeline
import json

# Coefficient d'énergie primaire électricité = 2,3 (3CL-DPE 2021, défaut)
res = lancer_pipeline("audit.json")

# Variante "réforme 2026" (EP élec = 1,9)
res = lancer_pipeline("audit.json", coef_ep_elec=1.9)

# Bâtiment en altitude (sélectionne la table climatique 400-800 m)
res = lancer_pipeline("audit.json", altitude_m=600)

# Forcer un générateur ou une ECS (sinon lus depuis l'audit)
res = lancer_pipeline("audit.json", generateur={"famille": "pac", "energie": "electricite"})

print(json.dumps(res, ensure_ascii=False, indent=2))
```

En ligne de commande :

```bash
python3 moteur_3cl_complet.py audit.json            # EP élec = 2,3
python3 moteur_3cl_complet.py audit.json 1.9         # EP élec = 1,9
```

---

## Ce que fait le moteur

1. **Lit les vraies données mesurées** de l'audit : surfaces opaques/ouvertures par
   façade, menuiseries (vitrage, châssis, dimensions, orientation), générateur réellement
   observé, ventilation par pièce, coefficient `b` de chaque paroi, mitoyenneté.
2. **Calcule l'enveloppe GV** : `GV = Σ b·S·U + ponts thermiques + renouvellement d'air`.
3. **Calcule le besoin de chauffage mensuel** avec apports gratuits (facteur F) et
   **intermittence** : `Cch = Bch · Ich · INT`.
4. **Calcule l'ECS, l'éclairage et les auxiliaires** selon les systèmes réels.
5. **Convertit en énergie primaire / CO₂** et **attribue l'étiquette DPE** (double seuil
   énergie + climat, la plus défavorable).
6. **Recalcule des scénarios de rénovation** (étapes conformes ≥ 2 classes / 2 postes
   d'isolation) avec coûts, factures et temps de retour.

Garde-fous intégrés : véranda traitée en espace tampon (exclue de la SHAB), locaux non
chauffés exclus, HSP robuste, lecture du générateur réel (pas de garde-fou marque erroné).

---

## Conformité par bloc de la méthode

| Bloc | § officiel | Statut | Détail |
|---|---|---|---|
| Besoin de chauffage (F, X, apports internes/solaires) | §2, §6 | ✅ Conforme | exposants inertie 3,6/2,9/2,5 ; `(3,18+0,34)·Sh + 90·(132/168)·Nadeq` |
| Surface Sud équivalente `Ssej = Σ Aᵢ·Swᵢ·Feᵢ·C1ᵢ,ⱼ` | §6.2 | ✅ Conforme | Sw par châssis/vitrage, C1 par orientation |
| Intermittence `INT = I0/(1+0,1·(G−1))` | §8 | ✅ Conforme | I0 tabulé, `G = GV/(Hsp·Sh)` |
| Consommation chauffage `Cch = Bch·Ich·INT` | §9 | ✅ Conforme | |
| ECS — besoin `1,163·Nadeq·56·(40−Tefs)·njj` | §11.1 | ✅ Conforme | Nadeq, njj (déc=24) |
| ECS — rendements (ballon élec, CET, chaudière, réseau) | §11.5/11.6/§14 | ✅ Conforme | `Iecs` par système, pertes de stockage |
| Rendements chauffage Re/Rd/Rr | §12.1/12.2/12.3 | ✅ Conforme | selon émetteur réel |
| SCOP PAC (air/eau, eau/eau, air/air) | §12.4.2 | ✅ Conforme | table par type × émetteur × zone × année |
| Éclairage `Cecl = Σ 0,9·1,4·Nhj/1000` | §16.1 | ✅ Conforme | coefficient C=0,9 |
| Tables climatiques DH19/Nref/E/Tefs | §18.2/§18.3 | ✅ Conforme | standard + inertie lourde, ≤400 m et 400-800 m |
| Énergie primaire / CO₂ / seuils DPE | arrêté DPE | ✅ Conforme | EP élec paramétrable (défaut 2,3) |
| U menuiseries `Ug → Uw` | §3.3 | ✅ Conforme | par vitrage + châssis |
| U parois opaques non isolées (Umur/Upb/Uph) | §3.2 | ✅ Conforme | défauts officiels |
| Plancher bas `Ue` (terre-plein/vide sanitaire/sous-sol) | §3.2.2 | ✅ Conforme | `Ue = f(Upb, 2S/P)` interpolé |
| Ponts thermiques `Σ kψ·l` | §3.4 | ✅ Conforme (longueurs estimées) | tables kpb/kpi/kph/krf/kmen |
| Renouvellement d'air `0,34·(Qvarep + Qvinf)` | §4 | 🟠 Conforme partiel | débits par type ; `Qvinf` simplifié |
| U murs **isolés** (`Umur_tab` par période) | §3.2.1 | 🟠 Approximé | grille perdue à l'extraction PDF |
| Rendement génération **chaudières combustion** | §13.2 | 🟠 Forfaitaire | profil de charge non implémenté |
| Masques solaires `Fe` | §6.2.2 | 🟡 Figé 0,9 | pas de données de masques |
| Altitude > 800 m | §18.x.3 | 🟡 Repli 400-800 m | table officielle sparse |
| Froid (Cfr) / PV / solaire / collectif | §10/§16.2/§17 | ❌ Absent | hors périmètre maison individuelle |

---

## Architecture du fichier

`moteur_3cl_complet.py` est un module autonome (aucune dépendance externe), organisé en sections :

| Section | Contenu |
|---|---|
| 1. Données climatiques | tables §18.2/§18.3 (DH19, Nref, E, Tefs), zones, C1, éclairage |
| 2. Coefficients & seuils | EP/CO₂ paramétrables, seuils DPE, exposants d'inertie |
| 3. Nadeq | nombre d'adultes équivalent (§11.1) |
| 4. U des parois | Umur/Upb/Uph, Ug/Uw/Uporte, Sw, **ponts thermiques §3.4**, **Ue §3.2.2** |
| 5. GV | déperditions enveloppe + renouvellement d'air §4 |
| 6. Besoin chauffage | Ssej §6.2, facteur F, **intermittence §8** |
| 7. ECS | besoin §11.1 |
| 8. Rendements & consos | SCOP PAC §12.4.2, COP CET §14.2, Cch/Cecs/éclairage/auxiliaires |
| 9. Adaptateur JSON | lecture des vraies données d'audit (`adapter_json`) |
| 10-11. Construction & calcul | `construire_batiment`, `calculer_batiment` |
| 12. Scénarios | gestes de rénovation, conformité étape 1 |
| 13. Coûts & factures | chiffrage indicatif |
| 14. Pipeline | `lancer_pipeline` |

---

## Format de sortie

```jsonc
{
  "identite": { ... },
  "parametres": {
    "coef_ep_elec": 2.3, "altitude_m": 0, "bande_altitude": "≤400 m",
    "table_climatique": "§18.3 inertie-lourde",
    "ponts_thermiques": { "PT_WK": 73.0, "lpb": 24.0, "lmen": 92.2, ... }
  },
  "garde_fous": { "alertes": [...], "generateur": {...}, "ventilation": "...", ... },
  "etat_initial": {
    "classe_finale": "F", "CEP": 353.1, "CEF": 153.5, "EGES": 12.1, "GV_WK": 748.1,
    "INT": { "I0": 0.9, "G": 3.2, "INT": 0.73 },
    "besoin_chauffage_kWh": 37272, "besoin_ecs_kWh": 1263,
    "ecs_systeme": { "famille": "ballon_elec", "Vs_L": 145, "Iecs": 1.574, ... },
    "decomposition_GV": [ ... ], "renouv_air": { ... }
  },
  "scenarios": { "P1_etape1": {...}, "P1_etape2": {...}, "P1_final": {...}, "P2_uneetape": {...} },
  "conformite_etape1": { "conforme": true, "gain_classes": 2, "postes_isolation": 2 },
  "note_methodologie": "..."
}
```

---

## Le coefficient d'énergie primaire

Le coefficient EP de l'électricité **détermine l'étiquette** :

| Coefficient | Référence | Sur l'audit de test |
|---|---|---|
| **2,3** (défaut) | canonique 3CL-DPE 2021 (arrêté 31/03/2021) | classe **F** (CEP 353) |
| **1,9** | variante « réforme 2026 » (à confirmer) | classe **E** (CEP 292) |

Paramétrable via `lancer_pipeline(..., coef_ep_elec=…)`.

---

## Limites résiduelles

Ce moteur **n'est pas un logiciel de certification** (qui passe le jeu de validation
officiel au kWh près). Approximations assumées et documentées :

- **Validation terrain absente** : aucune sortie comparée à un DPE certifié → la fiabilité
  estimée (~85 %) n'est pas mesurée.
- **`Umur_tab` des murs isolés** : grille perdue lors de l'extraction du PDF (exact en non isolé).
- **Rendement chaudières combustion** : forfaitaire (profil de charge §13.2 non implémenté).
- **Longueurs de ponts thermiques** estimées (périmètre, nb niveaux), pas relevées.
- **Masques solaires `Fe`** figés à 0,9.
- **> 800 m** replié sur 400-800 m.
- **Non couverts** : froid (§10), PV (§16.2), solaire thermique (§9.2/§11.3),
  multi-générateurs / base+appoint (§9.3-9.11), DPE collectif (§17).
- **Coûts/factures** : ordres de grandeur indicatifs (±25 %, hors aides).

Voir aussi [`APP_PY_MANQUANTS.md`](APP_PY_MANQUANTS.md) : plusieurs limites viennent des
**données non collectées** par l'app d'audit, pas du calcul.

---

## Tests

`test_moteur_3cl.py` — **49 tests** qui figent les valeurs et formules officielles
(non-régression). Runner intégré, sans dépendance :

```bash
python3 test_moteur_3cl.py     # 49 réussis, 0 échoués
pytest test_moteur_3cl.py      # si pytest installé
```

Les valeurs « golden » bout-en-bout sont dans la constante `GOLDEN_23` en tête du fichier :
si un changement de valeur est **voulu**, c'est le seul endroit à mettre à jour.

---

## Fichiers du projet

| Fichier | Rôle |
|---|---|
| `moteur_3cl_complet.py` | le moteur de calcul 3CL |
| `test_moteur_3cl.py` | jeu de tests de conformité (49 tests) |
| `MOTEUR_3CL.md` | ce document |
| `APP_PY_MANQUANTS.md` | données manquantes côté application d'audit |
