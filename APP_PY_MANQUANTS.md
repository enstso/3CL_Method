# Données manquantes dans `app.py` pour une conformité 3CL complète

> Ce document liste les champs que le moteur 3CL (`moteur_3cl_complet.py`) doit estimer
> ou supposer **parce que l'application d'audit (`app.py`) ne les collecte pas (ou les
> laisse vides)**. Tant que ces données ne remontent pas, certains calculs restent
> approximés même si le moteur, lui, est conforme.
>
> Légende impact : 🔴 change souvent la classe · 🟠 effet sensible · 🟡 secondaire.

---

## 1. Localisation & climat

| Champ manquant | État dans `app.py` | Pourquoi le moteur en a besoin | Impact |
|---|---|---|---|
| **Altitude du bâtiment (m)** | `bloc_1.localisation.altitude_bucket = "non_observable"` (placeholder, jamais renseigné) | Sélectionne la table climatique : ≤400 m / 400-800 m / >800 m (§18.2/§18.3). Une même maison passe de F à G entre 0 et 600 m. | 🔴 |
| **Zone climatique** | `zone_climatique = "non_observable"` | Le moteur la déduit du code postal (OK), mais une saisie/vérif éviterait les erreurs de département. | 🟡 |

**Action** : ajouter un champ `altitude_m` (numérique) au niveau `audit` — déductible automatiquement de la commune/code INSEE.

---

## 2. Enveloppe — parois opaques

| Champ manquant | État dans `app.py` | Besoin moteur | Impact |
|---|---|---|---|
| **Épaisseur des murs (cm)** | **absent** (0 occurrence de `epaisseur`) | `Umur0` de la pierre/maçonnerie dépend de l'épaisseur (1,5 à 3,2 W/m².K, §3.2.1.2). Sans, on plafonne à 2,5. | 🟠 |
| **Surface mesurée toiture/plancher (m²)** | seules les façades sont mesurées (`bloc_3_surfaces`) ; pas la toiture ni le plancher bas | Le moteur estime l'emprise = `SHAB / nb_niveaux`. Une vraie surface fiabiliserait GV. | 🟠 |
| **État d'isolation toiture & plancher bas** | `bloc_5B_toiture` / `bloc_5C_plancher_bas` donnent le matériau, pas clairement l'isolation | Détermine Uph/Upb (isolé → table par période ; sinon défauts 2,5 / 2,0). Actuellement supposé **non isolé**. | 🟠 |
| **Type d'isolation des murs (ITI / ITE / ITR)** | `isolation.presente` (oui/non) mais pas le type | Détermine les ponts thermiques (§3.4) et le Umur isolé. Défaut ITI. | 🟡 |
| **Nombre de niveaux chauffés** | `nb_levels` existe mais **null** en pratique | Emprise au sol, longueurs de ponts thermiques (lpi, lrf). Estimé via escalier/SHAB. | 🟡 |
| **Périmètre / dimensions au sol** | longueurs de façades parfois présentes (`longueur_m`) | Longueurs de ponts thermiques §3.4. Repli sur `4·√emprise`. | 🟡 |

---

## 3. Enveloppe — menuiseries

| Champ manquant | État | Besoin | Impact |
|---|---|---|---|
| **Année de pose des menuiseries** | absente | Double vitrage ≥2006 = argon (Ug 1,8) vs avant = air (Ug 2,8). Défaut « ancien » si bâti <1948. | 🟠 |
| **Position dans le mur (nu ext / tunnel / nu int)** | absente | Pont thermique menuiserie/mur §3.4. Déduit du matériau (pierre → tunnel). | 🟡 |
| **Présence de retour d'isolant** | absente | Pont thermique menuiserie §3.4. | 🟡 |
| **Protection solaire / masques** | `protection_solaire.presence` (oui/non) mais pas la géométrie | Facteur d'ensoleillement `Fe` (§6.2.2) figé à 0,9 faute de données de masques (balcons, horizon). | 🟡 |

> ✅ Déjà bien collectés : `type_vitrage`, `materiau_chassis`, `dimensions_unite_cm`,
> `orientation`, `surface_opaque_m2`, `surface_ouvertures_m2`, `coefficient_b`, `is_mitoyen`.

---

## 4. Systèmes — chauffage

| Champ manquant | État | Besoin | Impact |
|---|---|---|---|
| **Année d'installation du générateur** | `qualifiants_D18.annee` existe mais **null** (ex. PAC Frisquet) | SCOP PAC (§12.4.2) et Rg chaudière (§13.2) dépendent de l'année. Défaut « récent ». | 🔴 |
| **Puissance nominale Pn (kW)** | `puissance_kW = null` | Profil de charge des chaudières (§13.2) et pertes récupérées (§9.1.1). | 🟠 |
| **Équipement d'intermittence / programmateur** | non collecté | Facteur INT (§8) : I0 dépend de la présence d'un programmateur (absent / central / pièce). Défaut « absent ». | 🟠 |
| **Température de distribution (haute / basse temp)** | non collecté | Rd chauffage (§12.2) : 0,88 (≥65 °C) vs 0,91 (<65 °C). | 🟡 |
| **Robinets thermostatiques (généralisé ?)** | `robinet_thermo` par émetteur, parfois `indetermine` | Rr (§12.3) : 0,95 (avec) vs 0,90 (sans). | 🟡 |
| **Réseau de distribution isolé ?** | non collecté | Rd (§12.2) isolé vs non isolé. | 🟡 |

---

## 5. Systèmes — ECS

| Champ manquant | État | Besoin | Impact |
|---|---|---|---|
| **Producteur ECS identifié** | `bloc_8_ECS.production_dans_la_piece` souvent vide / `indetermine` | Détermine le vecteur et l'`Iecs` : ballon élec vs CET vs PAC double service vs chaudière. Défaut **ballon élec** (conservateur). Sur PAC, la classe peut bouger. | 🔴 |
| **Type de CET (air ext / air extrait / double service)** | absent | COP CET (§14.2). | 🟠 |
| **Volume du ballon (litres)** | absent | Pertes de stockage `Qg,w` (§11.6.2). Défaut ≈ 75·Nadeq. | 🟡 |
| **Localisation du ballon (volume chauffé ou non)** | absent | Rendement de distribution ECS (§11.5.1 : 0,83 / 0,87 / 0,93). | 🟡 |

---

## 6. Systèmes — ventilation

| Champ manquant | État | Besoin | Impact |
|---|---|---|---|
| **Année d'installation de la VMC** | absente | `Qvarepconv` dépend du millésime (ex. VMC SF auto : 1,50 avant 2012 vs 1,32 après) §4. | 🟡 |
| **Type précis (hygro A/B, DF avec/sans échangeur)** | `type_principal_observe` assez grossier | Débits conventionnels §4. | 🟡 |

---

## 7. Autres usages (cas non couverts par manque de données)

| Donnée manquante | État | Permettrait | Impact |
|---|---|---|---|
| **Climatisation (si présente)** | `has_cooling` collecté (= false ici) | Besoin de froid Cfr (§10) — non implémenté côté moteur non plus. | 🟡 |
| **Production PV / panneaux solaires** | `panneaux_solaires` (= false ici) ; pas de puissance/surface | Production d'électricité §16.2. | 🟡 |
| **Solaire thermique (chauffage/ECS)** | non collecté | §9.2 / §11.3. | 🟡 |
| **Nombre d'occupants réel** | `nombre_occupants` existe mais **null** | Le moteur utilise le Nadeq conventionnel (correct pour le DPE) ; l'occupant réel sert surtout aux scénarios. | 🟡 |
| **Mitoyenneté : sens thermique** | `is_mitoyen=true` mais `coefficient_b=1` (donne sur extérieur) — **ambigu** | Clarifier si « mitoyen » = forme du bâti ou contact thermique avec un autre logement chauffé (b≈0) / LNC (b≈0,95). | 🟠 |

---

## Synthèse — priorités de collecte côté `app.py`

1. 🔴 **Altitude** (auto depuis la commune) — sélectionne la table climatique.
2. 🔴 **Année d'installation des systèmes** (PAC/chaudière/ECS/VMC) — SCOP, COP, Rg, débits.
3. 🔴 **Producteur ECS** (ballon élec / CET / PAC double service / chaudière mixte).
4. 🟠 **Épaisseur + état d'isolation** des murs, toiture, plancher bas.
5. 🟠 **Surfaces mesurées** toiture & plancher bas (au lieu de l'estimation par emprise).
6. 🟠 **Puissance Pn** et **équipement d'intermittence** du chauffage.
7. 🟠 Lever l'**ambiguïté `is_mitoyen` vs `coefficient_b`**.

> Tant que ces champs ne remontent pas, le moteur reste **plus précis que ses données
> d'entrée** : il applique les bonnes formules sur des hypothèses par défaut. Le gain de
> fiabilité le plus rentable aujourd'hui est **côté collecte (`app.py`)**, pas côté calcul.
