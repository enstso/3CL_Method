#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MOTEUR 3CL-DPE 2021 — version corrigée et alignée sur l'arrêté du 31/03/2021 (Annexe 1)
=======================================================================================

Réécriture conforme du moteur de pré-audit. Par rapport à la première version, cette
version :

  1. INGÈRE LES VRAIES DONNÉES MESURÉES de l'audit (surfaces opaques/ouvertures par
     façade, menuiseries avec vitrage/châssis/dimensions, générateur réellement
     observé, ventilation par pièce, coefficient b de chaque paroi) au lieu de ratios
     forfaitaires. -> adapter_json()
  2. Ajoute le FACTEUR D'INTERMITTENCE INT (§8) :  Cch = Bch · Ich · INT.
  3. Sélectionne automatiquement les tables climatiques §18.2 (standard) ou §18.3
     (bâtiment à inertie lourde, parois anciennes) — saison de chauffe plus courte.
  4. Calcule la SURFACE SUD ÉQUIVALENTE Ssej = Σ Ai·Swi·Fei·C1i,j (§6.2) à partir des
     baies réelles, au lieu d'un scalaire figé.
  5. Corrige le RENOUVELLEMENT D'AIR : DR = 0,34·(Qvarep + Qvinf), débits Qvarepconv
     par type de ventilation (§4), et infiltration Qvinf via Q4Pa / Q4Paconv (§4).
  6. Corrige l'ÉCLAIRAGE (coefficient C = 0,9, §16.1).
  7. Calcule les U des MENUISERIES depuis le vitrage et le châssis (Ug→Uw, §3.3) au
     lieu d'un U = 3,0 figé, et les U des parois opaques via l'arbre Umur/Uph/Upb (§3.2).
  8. Coefficient d'ÉNERGIE PRIMAIRE de l'électricité PARAMÉTRABLE (défaut 2,3 = valeur
     canonique 3CL-DPE 2021 ; possibilité de basculer sur 1,9 « réforme 2026 »).
  9. Supprime le garde-fou « Frisquet = gaz » (factuellement faux : Frisquet fabrique
     des PAC) et lit le générateur réellement déclaré.

LIMITES RÉSIDUELLES (honnêteté méthodologique) — voir bloc CONFORMITE en fin de fichier.
Ce moteur N'EST PAS un moteur de certification (qui passe le jeu de validation officiel
au kWh près). Les profils de charge des chaudières (§13.2), le SCOP détaillé des PAC
(§12.4.2), les ponts thermiques par liaison Σk·l (§3.4) et les masques solaires (Fe)
restent approchés. Il vise une conformité STRUCTURELLE forte et une exploitation fidèle
des données d'audit, suffisante pour un pré-audit OPQIBI 1911.

UTILISATION :
    from moteur_3cl_complet import lancer_pipeline
    res = lancer_pipeline("audit.json")                     # défaut EP élec = 2,3
    res = lancer_pipeline("audit.json", coef_ep_elec=1.9)   # variante réforme 2026
    import json; print(json.dumps(res, ensure_ascii=False, indent=2))

EN LIGNE DE COMMANDE :
    python moteur_3cl_complet.py audit.json [coef_ep_elec]
"""
import sys, json, copy

# ======================================================================
# 1. DONNÉES CLIMATIQUES OFFICIELLES (Annexe 1 §18)
# ======================================================================
MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
        "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]

# §11.1 — nombre de jours d'occupation par mois (décembre = 24 : absence d'une semaine)
NJJ = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 24]

ZONES = ["H1a", "H1b", "H1c", "H2a", "H2b", "H2c", "H2d", "H3"]
_ZI = {z: i for i, z in enumerate(ZONES)}   # index colonne d'une zone

# Zone climatique par département (Annexe 1 §18.1)
DEPT_ZONE = {
 "01":"H1c","02":"H1a","03":"H1c","04":"H2d","05":"H1c","06":"H3","07":"H2d","08":"H1b",
 "09":"H2c","10":"H1b","11":"H3","12":"H2c","13":"H3","14":"H1a","15":"H1c","16":"H2b",
 "17":"H2b","18":"H2b","19":"H1c","2A":"H3","2B":"H3","21":"H1c","22":"H2a","23":"H1c",
 "24":"H2c","25":"H1c","26":"H2d","27":"H1a","28":"H1a","29":"H2a","30":"H3","31":"H2c",
 "32":"H2c","33":"H2c","34":"H3","35":"H2a","36":"H2b","37":"H2b","38":"H1c","39":"H1c",
 "40":"H2c","41":"H2b","42":"H1c","43":"H1c","44":"H2b","45":"H1b","46":"H2c","47":"H2c",
 "48":"H2d","49":"H2b","50":"H2a","51":"H1b","52":"H1b","53":"H2b","54":"H1b","55":"H1b",
 "56":"H2a","57":"H1b","58":"H1b","59":"H1a","60":"H1a","61":"H1a","62":"H1a","63":"H1c",
 "64":"H2c","65":"H2c","66":"H3","67":"H1b","68":"H1b","69":"H1c","70":"H1b","71":"H1c",
 "72":"H2b","73":"H1c","74":"H1c","75":"H1a","76":"H1a","77":"H1a","78":"H1a","79":"H2b",
 "80":"H1a","81":"H2c","82":"H2c","83":"H3","84":"H2d","85":"H2b","86":"H2b","87":"H1c",
 "88":"H1b","89":"H1b","90":"H1b","91":"H1a","92":"H1a","93":"H1a","94":"H1a","95":"H1a",
}

# ---------------------------------------------------------------------------
# §18.2.1 — SOLLICITATIONS STANDARD (altitude ≤ 400 m). Ordre des colonnes = ZONES.
# ---------------------------------------------------------------------------
STD_DH19 = {
 "H1a":[11712.4,9966.8,7922.7,5877.4,2762.0,0,0,0,2264.1,3645.4,6861.0,9573.3],
 "H1b":[10180.7,8874.7,8207.7,5914.4,3555.9,104.7,0,0,215.8,4109.7,8473.8,10452.5],
 "H1c":[10855.3,9690.3,7369.8,5072.2,2340.3,410.0,0,0,0,3330.7,7720.0,10884.4],
 "H2a":[9307.3,9402.9,7252.2,5896.3,3619.8,880.2,0,0,1608.5,4334.8,6404.0,8679.6],
 "H2b":[9119.8,9503.7,7178.0,5583.5,3506.8,824.0,0,0,0,3722.0,7387.1,9081.0],
 "H2c":[9812.8,7883.1,6489.1,4888.0,121.4,0,0,0,1388.2,2804.7,6725.2,9535.9],
 "H2d":[10042.0,8913.2,6834.6,4193.0,877.2,0,0,0,0,1788.4,6851.3,15639.4],
 "H3": [9264.6,6041.6,6118.4,3445.8,0,0,0,0,0,911.8,6044.6,7659.1],
}
STD_NREF19 = {
 "H1a":[744,672,738,695,438,0,0,0,402,644,715,744],
 "H1b":[744,672,737,664,558,24,0,0,47,568,720,744],
 "H1c":[741,672,730,640,499,71,0,0,0,396,717,744],
 "H2a":[744,672,727,698,636,179,0,0,269,693,720,744],
 "H2b":[744,672,737,677,597,180,0,0,0,556,716,744],
 "H2c":[744,670,699,652,15,0,0,0,228,542,693,744],
 "H2d":[738,672,699,560,133,0,0,0,0,270,683,744],
 "H3": [744,664,715,586,0,0,0,0,0,120,690,739],
}
STD_E = {  # ensoleillement paroi sud verticale (kWh/m²)
 "H1a":[38.36,37.47,77.61,86.79,53.63,0,0,0,54.18,61.45,43.04,34.26],
 "H1b":[31.13,45.92,61.88,79.71,86.58,1.39,0,0,3.04,61.93,33.95,37.72],
 "H1c":[47.86,55.90,91.20,86.83,81.59,11.40,0,0,0,39.01,45.76,33.59],
 "H2a":[39.47,61.19,95.11,84.18,87.48,29.28,0,0,44.42,61.93,63.38,41.26],
 "H2b":[32.40,59.81,73.50,89.72,87.98,25.33,0,0,0,67.13,42.57,27.50],
 "H2c":[40.40,63.77,110.02,86.61,3.53,0,0,0,53.63,72.63,63.30,38.16],
 "H2d":[98.24,100.73,116.26,104.57,15.87,0,0,0,0,43.29,87.35,85.07],
 "H3": [92.47,91.37,109.83,111.07,0,0,0,0,0,4.98,85.22,75.00],
}
# ---------------------------------------------------------------------------
# §18.3.1 — SOLLICITATIONS « INERTIE LOURDE, PAROIS ANCIENNES » (altitude ≤ 400 m).
# Saison de chauffe raccourcie : seuls les mois de mi-saison diffèrent du §18.2.
# ---------------------------------------------------------------------------
LOURD_DH19 = {
 "H1a":[11712.4,9966.8,7922.7,5877.4,1069.9,0,0,0,740.6,3645.4,6861.0,9573.3],
 "H1b":[10180.7,8874.7,8207.7,5914.4,2174.8,0,0,0,0,3218.1,8473.8,10452.5],
 "H1c":[10855.3,9690.3,7369.8,5072.2,1543.9,0,0,0,0,1865.2,7720.0,10884.4],
 "H2a":[9307.3,9402.9,7252.2,5896.3,3070.0,0,0,0,0,4227.7,6404.0,8679.6],
 "H2b":[9119.8,9503.7,7178.0,5583.5,3027.1,0,0,0,0,2055.7,7387.1,9081.0],
 "H2c":[9812.8,7883.1,6489.1,3120.2,0,0,0,0,0,2791.8,6725.2,9535.9],
 "H2d":[10042.0,8913.2,6834.6,3813.8,0,0,0,0,0,370.0,6851.3,15639.4],
 "H3": [9264.6,6041.6,6118.4,2469.9,0,0,0,0,0,0,5536.8,7659.1],
}
LOURD_NREF19 = {
 "H1a":[744,672,738,695,172,0,0,0,119,644,715,744],
 "H1b":[744,672,737,664,310,0,0,0,0,434,720,744],
 "H1c":[741,672,730,640,324,0,0,0,0,144,717,744],
 "H2a":[744,672,727,698,519,0,0,0,0,656,720,744],
 "H2b":[744,672,737,677,502,0,0,0,0,272,716,744],
 "H2c":[744,670,699,412,0,0,0,0,0,533,693,744],
 "H2d":[738,672,699,482,0,0,0,0,0,53,683,744],
 "H3": [744,664,715,390,0,0,0,0,0,0,601,739],
}
LOURD_E = {
 "H1a":[38.36,37.47,77.61,86.79,19.19,0,0,0,16.11,61.45,43.04,34.26],
 "H1b":[31.13,45.92,61.88,79.71,48.02,0,0,0,0,52.89,33.95,37.72],
 "H1c":[47.86,55.90,91.20,86.83,41.69,0,0,0,0,13.39,45.76,33.59],
 "H2a":[39.47,61.19,95.11,84.18,71.22,0,0,0,0,59.63,63.38,41.26],
 "H2b":[32.40,59.81,73.50,89.72,62.90,0,0,0,0,37.37,42.57,27.50],
 "H2c":[40.40,63.77,110.02,61.26,0,0,0,0,0,68.99,63.30,38.16],
 "H2d":[98.24,100.73,116.26,91.41,0,0,0,0,0,9.68,87.35,85.07],
 "H3": [92.47,91.37,109.83,79.80,0,0,0,0,0,0,71.76,75.00],
}
# ---------------------------------------------------------------------------
# §18.2.2 / §18.3.2 — SOLLICITATIONS altitude 400-800 m (standard et inertie lourde).
# Données vérifiées contre le texte officiel. >800 m (§18.2.3/§18.3.3) : repli sur
# 400-800 m avec alerte (table >800 m sparse — zones H1a/H2a/H2b non définies).
# ---------------------------------------------------------------------------
STD_DH19_400_800 = {
 "H1a":[13200.4,11310.8,9402.4,7283.3,4359.2,2644,1025.7,1095.6,4046.6,4977.9,8298.6,11061.3],
 "H1b":[11668.7,10218.7,9689.8,7285,4759.3,152.7,0,588.9,4119.6,5278.8,9913.8,11940.5],
 "H1c":[12341.2,11034.3,8843.1,6396.5,3424.8,2088.6,0,0,1398.1,5280.4,9154.2,12372.4],
 "H2a":[10795.3,10746.9,8719.6,7309.9,4964.6,1396.7,0,0,2390.1,5770.5,7844,10167.6],
 "H2b":[10607.8,10847.7,8657.9,6967.5,4732.4,1309.3,0,0,2056.2,5365.9,8822,10569],
 "H2c":[11300.8,9225,7919.8,6225.4,1748.7,0,0,0,1887.2,3962.5,8128.7,11023.9],
 "H2d":[11520.5,10257.2,8257.8,5355.9,2038.1,0,0,0,0,4000.2,8239.6,18255.9],
 "H3":[10752.6,7375.6,7568.3,4804.5,0,0,0,0,0,1871.3,7441.6,9142.7],
}
STD_NREF19_400_800 = {
 "H1a":[744,672,741,710,635,514,216,233,621,683,720,744],
 "H1b":[744,672,744,700,631,24,0,95,658,603,720,744],
 "H1c":[744,672,743,680,582,375,0,0,250,652,718,744],
 "H2a":[744,672,741,712,706,231,0,0,346,736,720,744],
 "H2b":[744,672,741,704,644,227,0,0,311,693,719,744],
 "H2c":[744,672,726,685,259,0,0,0,272,617,709,744],
 "H2d":[742,672,721,607,277,0,0,0,0,597,704,744],
 "H3":[744,670,730,670,0,0,0,0,0,240,704,744],
}
STD_E_400_800 = {
 "H1a":[38.4,37.5,77.6,86.8,87.8,84.7,37.6,33.1,94.3,61.5,43.0,34.3],
 "H1b":[31.1,45.9,61.9,79.7,86.6,1.4,0,14.8,96.4,61.9,34.0,37.7],
 "H1c":[47.9,55.9,91.2,86.8,81.6,69.0,0,0,41.5,66.9,45.8,33.6],
 "H2a":[39.5,61.2,95.1,84.2,87.5,32.4,0,0,48.5,61.9,63.4,41.3],
 "H2b":[32.4,59.8,73.5,89.7,84.1,27.6,0,0,46.3,87.3,42.6,27.5],
 "H2c":[40.4,63.8,110.0,86.6,38.6,0,0,0,53.6,72.6,63.3,38.2],
 "H2d":[98.2,100.7,116.3,104.6,34,0,0,0,0,85.0,87.3,85.1],
 "H3":[92.5,91.4,109.8,115.1,0,0,0,0,0,33.7,85.2,75],
}
STD_TEFS_400_800 = {
 "H1a":[5.8,3.5,4.9,7.1,9.4,13.1,14.1,15.8,13.9,12.7,10.5,7.2],
 "H1b":[4.9,4.1,4.4,5.6,9.3,12.9,14.9,15.3,14.8,12.6,8.5,5.9],
 "H1c":[4.1,2.4,6.5,7,12.1,13.7,16.2,16.8,16,13.8,9.3,5.3],
 "H2a":[6.9,5.2,6.2,7.6,9.1,14.3,16.7,15.1,16.2,13.9,11.3,8.5],
 "H2b":[7,4.8,6.7,7.6,10.9,13.3,15.8,16,16.1,13.5,10.4,7.2],
 "H2c":[7.8,7.5,8.2,9.3,12.9,15.5,17.8,17.8,17.7,15.7,12,7.8],
 "H2d":[6.6,6.5,7.4,10.9,14.7,16,21.6,18.9,20.9,16.4,12.1,7.4],
 "H3":[6.4,9.7,9.4,10,15.2,18.7,19.4,23.4,18,17.8,12.7,10.1],
}
LOURD_DH19_400_800 = {
 "H1a":[13200.4,11310.8,9402.4,7283.3,4359.2,1795.8,0,0,3385.3,4977.9,8298.6,11061.3],
 "H1b":[11668.7,10218.7,9689.8,7285,2826.2,0,0,0,2766.9,5278.8,9913.8,11940.5],
 "H1c":[12341.2,11034.3,8843.1,6396.5,3424.8,729.2,0,0,1458,5280.4,9154.2,12372.4],
 "H2a":[10795.3,10746.9,8719.6,7309.9,4465,0,0,0,442.1,5770.5,7844,10167.6],
 "H2b":[10607.8,10847.7,8657.9,6967.5,4254.8,0,0,0,0,5365.9,8822,10569],
 "H2c":[11300.8,9225,7919.8,6225.4,1907.2,0,0,0,0,3925.9,8128.7,11023.9],
 "H2d":[11520.5,10257.2,8257.8,5355.9,69.5,0,0,0,0,2673.9,8239.6,18255.9],
 "H3":[10752.6,7375.6,7568.3,3284.2,0,0,0,0,0,151.2,7441.6,9142.7],
}
LOURD_NREF19_400_800 = {
 "H1a":[744,672,741,710,635,358,0,0,494,683,720,744],
 "H1b":[744,672,744,700,337,0,0,0,430,603,720,744],
 "H1c":[744,672,743,680,582,121,0,0,263,652,718,744],
 "H2a":[744,672,741,712,617,0,0,0,72,736,720,744],
 "H2b":[744,672,741,704,564,0,0,0,0,693,719,744],
 "H2c":[744,672,726,685,285,0,0,0,0,604,709,744],
 "H2d":[742,672,721,607,18,0,0,0,0,376,704,744],
 "H3":[744,670,730,434,0,0,0,0,0,24,704,744],
}
LOURD_E_400_800 = {
 "H1a":[38.4,37.5,77.6,86.8,87.8,60.5,0,0,67.8,61.5,43.0,34.3],
 "H1b":[31.1,45.9,61.9,79.7,48.0,0,0,0,57.8,61.9,34.0,37.7],
 "H1c":[47.9,55.9,91.2,86.8,81.6,24.2,0,0,43.6,66.9,45.8,33.6],
 "H2a":[39.5,61.2,95.1,84.2,76.4,0,0,0,5.8,61.9,63.4,41.3],
 "H2b":[32.4,59.8,73.5,89.7,66.2,0,0,0,0,87.3,42.6,27.5],
 "H2c":[40.4,63.8,110.0,86.6,45.7,0,0,0,0,69.0,63.3,38.2],
 "H2d":[98.2,100.7,116.3,104.6,1.7,0,0,0,0,50.3,87.3,85.1],
 "H3":[92.5,91.4,109.8,79.8,0,0,0,0,0,0.8,85.2,75],
}

# Température d'eau froide sanitaire (§18.2/18.3 : identique pour std et lourd, ≤400 m)
TEFS = {
 "H1a":[7.8,5.5,6.9,9.1,11.4,15.1,16.1,17.8,15.9,14.7,12.5,9.2],
 "H1b":[6.9,6.1,6.4,7.6,11.3,14.9,16.9,17.3,16.8,14.6,10.5,7.9],
 "H1c":[6.1,4.4,8.5,9.0,14.1,15.7,18.2,18.8,18.0,15.8,11.3,7.3],
 "H2a":[8.9,7.2,8.2,9.6,11.1,16.3,18.7,17.1,18.2,15.9,13.3,10.5],
 "H2b":[9.0,6.8,8.7,9.6,12.9,15.3,17.8,18.0,18.1,15.5,12.4,9.2],
 "H2c":[9.8,9.5,10.2,11.3,14.9,17.5,19.8,19.8,19.7,17.7,14.0,9.8],
 "H2d":[8.6,8.5,9.4,12.9,16.7,18.0,23.6,20.9,22.9,18.4,14.1,9.4],
 "H3": [8.4,11.7,11.4,12.0,17.2,20.7,21.4,25.4,20.0,19.8,14.7,12.1],
}

# §16.1 — nombre moyen d'heures d'éclairage par jour, par zone et par mois
NH_ECL_JOUR = {
 "H1a":[7,6,5,3,2,1,1,3,4,6,6,7], "H1b":[6,6,5,3,2,1,1,3,4,6,6,6],
 "H1c":[6,6,5,3,2,1,2,3,4,6,6,6], "H2a":[7,6,5,3,2,1,1,3,4,6,6,7],
 "H2b":[7,6,5,3,2,1,2,3,4,6,6,7], "H2c":[6,6,5,4,2,2,2,3,5,6,6,6],
 "H2d":[6,6,5,4,2,2,2,3,5,6,6,6], "H3":[6,6,5,4,2,2,2,3,4,6,5,6],
}

# §18.5 — coefficient d'orientation/inclinaison C1 pour les baies VERTICALES (≥75°),
# par zone, orientation cardinale et mois. (Sud vertical = 1,00 par définition.)
# Zones extraites du texte officiel ; les zones non listées retombent sur H1a.
C1_VERT = {
 "H1a": {
   "sud":  [1.00]*12,
   "ouest":[0.43,0.47,0.58,0.79,1.05,1.25,1.13,0.86,0.76,0.58,0.42,0.38],
   "nord": [0.31,0.32,0.37,0.50,0.65,0.75,0.70,0.53,0.41,0.32,0.36,0.25],
   "est":  [0.40,0.51,0.63,0.84,1.01,1.16,1.14,0.86,0.66,0.47,0.51,0.35]},
 "H1b": {
   "sud":  [1.00]*12,
   "ouest":[0.41,0.53,0.67,0.91,1.23,1.22,1.16,0.98,0.74,0.69,0.48,0.49],
   "nord": [0.27,0.35,0.38,0.49,0.66,0.78,0.74,0.55,0.35,0.40,0.37,0.33],
   "est":  [0.37,0.49,0.59,0.76,0.99,1.11,1.06,0.83,0.56,0.47,0.47,0.39]},
 "H1c": {
   "sud":  [1.00]*12,
   "ouest":[0.46,0.48,0.64,0.60,1.22,1.26,1.26,1.03,0.78,0.62,0.53,0.42],
   "nord": [0.35,0.30,0.35,0.48,0.70,0.77,0.71,0.57,0.48,0.36,0.35,0.26],
   "est":  [0.49,0.47,0.58,1.09,1.00,1.20,1.10,0.90,0.67,0.47,0.42,0.35]},
 "H2a": {
   "sud":  [1.00]*12,
   "ouest":[0.42,0.53,0.56,0.87,1.11,1.14,1.08,0.92,0.70,0.49,0.46,0.38],
   "nord": [0.28,0.33,0.35,0.51,0.65,0.77,0.74,0.55,0.37,0.33,0.32,0.24],
   "est":  [0.39,0.48,0.66,0.85,1.08,1.27,1.14,0.97,0.70,0.54,0.46,0.34]},
}


def zone_from_dept(dept):
    """Zone climatique à partir du n° de département ('01'..'95','2A','2B')."""
    d = str(dept)
    if d in ("2A", "2B"):
        return DEPT_ZONE.get(d)
    return DEPT_ZONE.get(d.zfill(2), None)


def sollicitations(zone, inertie_lourde_ancienne, altitude_m=0):
    """
    Retourne (DH19, NREF19, E) selon la zone, l'inertie (§18.2 standard / §18.3 lourde)
    et la bande d'altitude : ≤400 m (§18.2.1/§18.3.1) ou 400-800 m (§18.2.2/§18.3.2).
    >800 m (§18.2.3/§18.3.3) : repli sur 400-800 m (table >800 m sparse) — alerte côté appelant.
    """
    if altitude_m and altitude_m > 400:
        if inertie_lourde_ancienne:
            return LOURD_DH19_400_800[zone], LOURD_NREF19_400_800[zone], LOURD_E_400_800[zone]
        return STD_DH19_400_800[zone], STD_NREF19_400_800[zone], STD_E_400_800[zone]
    if inertie_lourde_ancienne:
        return LOURD_DH19[zone], LOURD_NREF19[zone], LOURD_E[zone]
    return STD_DH19[zone], STD_NREF19[zone], STD_E[zone]


def tefs_zone(zone, altitude_m=0):
    """Température d'eau froide sanitaire selon la zone et la bande d'altitude."""
    if altitude_m and altitude_m > 400:
        return STD_TEFS_400_800[zone]
    return TEFS[zone]


# ======================================================================
# 2. COEFFICIENTS ÉNERGIE PRIMAIRE / CO2 ET SEUILS D'ÉTIQUETTE
# ======================================================================
# Coefficient d'énergie primaire. L'électricité est PARAMÉTRABLE :
#   2.3 = valeur canonique 3CL-DPE 2021 (défaut, conforme arrêté 31/03/2021)
#   1.9 = variante « réforme » évoquée pour 2026 (à activer explicitement)
def facteurs_ep(coef_ep_elec=2.3):
    return {
        "electricite": coef_ep_elec, "gaz": 1.0, "propane": 1.0, "gpl": 1.0,
        "fioul": 1.0, "bois": 1.0, "granules": 1.0, "reseau": 1.0,
    }

FACTEUR_CO2 = {  # kgCO2/kWh EF (contenu CO2 du DPE)
    "electricite": 0.079, "gaz": 0.227, "propane": 0.272, "gpl": 0.272,
    "fioul": 0.324, "bois": 0.030, "granules": 0.030, "reseau": 0.000,
}

# Seuils des étiquettes DPE (arrêté DPE) — double seuil Cep (kWhEP/m²/an) ET GES (kgCO2/m²/an)
SEUILS_ENERGIE = [("A",70),("B",110),("C",180),("D",250),("E",330),("F",420),("G",float("inf"))]
SEUILS_CLIMAT  = [("A",6),("B",11),("C",30),("D",50),("E",70),("F",100),("G",float("inf"))]

# §6.1 / §7 — exposant n du facteur d'apports F selon l'inertie
EXP_INERTIE = {"tres_legere":2.5, "legere":2.5, "moyenne":2.9, "lourde":3.6, "tres_lourde":3.6}

# §6.1 — apports internes : (3,18 équipements + 0,34 éclairage) W/m² ; 90 W/adulte ; 132/168
A_INTERNE_SURF = 3.18 + 0.34
A_OCCUP_W = 90.0
PONDERATION_OCCUP = 132.0 / 168.0


def _classe(valeur, seuils):
    for nom, borne in seuils:
        if valeur <= borne:
            return nom
    return "G"


# ======================================================================
# 3. NOMBRE D'ADULTES ÉQUIVALENT (§11.1)
# ======================================================================
def calc_nadeq(shab, nb_logements=1):
    """Nadeq pour logement individuel (§11.1)."""
    sh_moy = shab / nb_logements
    if sh_moy < 30:
        nmax = 1.0
    elif sh_moy < 70:
        nmax = 1.75 - 0.01875 * (70 - sh_moy)
    else:
        nmax = 0.025 * sh_moy
    if nmax < 1.75:
        nadeq = nb_logements * nmax
    else:
        nadeq = nb_logements * (1.75 + 0.3 * (nmax - 1.75))
    return nadeq, nmax


# ======================================================================
# 4. U DES PAROIS (§3.2, §3.3)
# ======================================================================
# §3.2.1.2 — Umur0 (mur non isolé) pour pierre/moellons « un seul matériau », par épaisseur (cm)
_UMUR0_PIERRE = {20:3.2, 25:2.85, 30:2.65, 35:2.45, 40:2.3, 45:2.15, 50:2.05,
                 55:1.90, 60:1.80, 65:1.75, 70:1.65, 75:1.55, 80:1.50}
# Umur0 par défaut par grande famille de matériau (épaisseur inconnue) — valeurs prudentes
_UMUR0_DEFAUT = {
    "pierre": 2.5,            # min(Umur0; 2,5) ; pierre épaisse inconnue -> plafond 2,5
    "maconnerie_lourde": 2.5, # brique pleine / moellon
    "beton": 2.5,
    "brique_creuse": 2.0,
    "ossature_bois": 1.7,
    "platre": 3.33,
    "inconnu": 2.5,
}


def umur(materiau, isole, periode=None, u_connu=None):
    """
    Umur selon l'arbre §3.2.1.
      - u_connu fourni -> on le prend.
      - mur non isolé -> Umur_nu = min(Umur0; 2,5).
      - mur isolé (U inconnu) -> valeur de table par période (Umur_tab) plafonnée.
    Retourne (U, note).
    """
    if u_connu:
        return float(u_connu), f"Umur saisi = {u_connu}"
    mat = (materiau or "inconnu")
    u0 = _UMUR0_DEFAUT.get(mat, 2.5)
    if not isole:
        return min(u0, 2.5), f"Mur non isolé ({mat}) : Umur=min(Umur0;2,5)={min(u0,2.5):.2f}"
    # mur isolé sans R connu : valeurs de table simplifiées par période (Umur_tab)
    p = (periode or "").lower()
    if "avant 1948" in p or "1948" in p:
        u = 2.5
    elif "1974" in p or "1949" in p:
        u = 1.0
    elif "1982" in p or "1977" in p or "1975" in p:
        u = 0.8
    elif "2000" in p or "1989" in p or "1988" in p or "1983" in p:
        u = 0.5
    elif "2005" in p or "2001" in p:
        u = 0.45
    elif "2012" in p or "2006" in p:
        u = 0.4
    else:
        u = 0.3
    return min(u, u0), f"Mur isolé ({mat}, {periode}) : Umur_tab≈{u}"


def upb(isole, periode=None):
    """Plancher bas : Upb0 défaut = 2 (non isolé) ; sinon valeur de table (§3.2.2)."""
    if not isole:
        return 2.0, "Plancher bas non isolé : Upb=2,0"
    p = (periode or "").lower()
    u = 0.6 if ("avant 1948" in p or "1974" in p) else 0.35
    return u, f"Plancher bas isolé : Upb≈{u}"


def uph(isole, periode=None, combles_perdus=True):
    """Plancher haut / toiture : Uph0 défaut = 2,5 (non isolé) ; sinon table (§3.2.3)."""
    if not isole:
        return 2.5, "Plancher haut non isolé : Uph=2,5"
    p = (periode or "").lower()
    if "avant 1948" in p or "1974" in p:
        u = 0.40
    elif "2000" in p or "1982" in p:
        u = 0.30
    else:
        u = 0.20
    return u, f"Plancher haut isolé : Uph≈{u}"


# §3.3.1 — Ug par type de vitrage (vertical)
def ug_vitrage(type_vitrage, recent=False):
    t = (type_vitrage or "").lower()
    if "triple" in t:
        return 0.9 if recent else 1.1
    if "double" in t:
        # double récent (≥2006) argon/peu émissif ~1,8 ; ancien air sec ~2,8
        return 1.8 if recent else 2.8
    if "survitrage" in t:
        return 2.9
    return 5.8   # simple vitrage (§3.3.1 : Ug = 5,8)


# §3.3.2 — Uw = f(Ug, châssis, type) — tables « fenêtre battante » (Ug pas 0,5 → 4,0 puis 5,7→6)
_UW_FENETRE = {
 "bois":   {0.5:1.1,1.0:1.5,1.5:1.9,2.0:2.3,2.5:2.7,2.8:3.0,3.0:3.1,3.5:3.5,4.0:3.9,5.8:5.4},
 "pvc":    {0.5:0.9,1.0:1.3,1.5:1.7,2.0:2.1,2.5:2.4,2.8:2.7,3.0:2.8,3.5:3.2,4.0:3.6,5.8:4.9},
 "metal_rpt":{0.5:1.3,1.0:1.7,1.5:2.1,2.0:2.6,2.5:3.0,2.8:3.3,3.0:3.4,3.5:3.8,4.0:4.3,5.8:5.8},
 "metal":  {0.5:1.9,1.0:2.3,1.5:2.7,2.0:3.2,2.5:3.6,2.8:3.9,3.0:4.0,3.5:4.4,4.0:4.9,5.8:6.4},
}


def _interp(table, x):
    ks = sorted(table)
    if x <= ks[0]:
        return table[ks[0]]
    if x >= ks[-1]:
        return table[ks[-1]]
    lo = max(k for k in ks if k <= x)
    hi = min(k for k in ks if k >= x)
    if lo == hi:
        return table[lo]
    return table[lo] + (table[hi]-table[lo]) * (x-lo)/(hi-lo)


def uw_fenetre(materiau_chassis, ug):
    m = (materiau_chassis or "bois").lower()
    if "pvc" in m:
        key = "pvc"
    elif "bois" in m or "mixte" in m:
        key = "bois"
    elif "rupture" in m or "rpt" in m:
        key = "metal_rpt"
    elif "metal" in m or "alu" in m or "aluminium" in m:
        key = "metal"
    else:
        key = "bois"
    return round(_interp(_UW_FENETRE[key], ug), 2)


# §3.3.4 — U des portes
def uporte(materiau, type_vitrage):
    m = (materiau or "bois").lower()
    t = (type_vitrage or "").lower()
    if "metal" in m or "alu" in m:
        if "double" in t:
            return 4.8
        return 5.5
    # bois / PVC
    if "double" in t:
        return 3.3
    if "simple" in t:
        return 4.0      # porte bois/PVC < 30% vitrage simple
    return 3.5          # porte opaque pleine


# §3.3 — facteur solaire Sw (au nu extérieur) par châssis et vitrage (fenêtre battante)
_SW = {
 "bois":   {"simple":0.58,"double":0.52,"double_vir":0.45,"triple":0.46,"triple_vir":0.41},
 "pvc":    {"simple":0.54,"double":0.48,"double_vir":0.42,"triple":0.43,"triple_vir":0.39},
 "metal_rpt":{"simple":0.59,"double":0.53,"double_vir":0.46,"triple":0.47,"triple_vir":0.42},
 "metal":  {"simple":0.61,"double":0.55,"double_vir":0.48,"triple":0.49,"triple_vir":0.44},
}


def sw_baie(materiau_chassis, type_vitrage, recent=False):
    m = (materiau_chassis or "bois").lower()
    if "pvc" in m:
        key = "pvc"
    elif "rupture" in m or "rpt" in m:
        key = "metal_rpt"
    elif "metal" in m or "alu" in m:
        key = "metal"
    else:
        key = "bois"
    t = (type_vitrage or "double").lower()
    if "triple" in t:
        vt = "triple_vir" if recent else "triple"
    elif "double" in t:
        vt = "double_vir" if recent else "double"
    else:
        vt = "simple"
    return _SW[key][vt]


# ── §3.4 — Ponts thermiques (valeurs linéiques kψ par défaut, W/m.K) ──
_KPB = {  # liaison plancher bas/mur : [isolation mur][isolation plancher bas]
 "non_isole":{"non_isole":0.39,"ITI":0.47,"ITE":0.8,"ITI_ITE":0.47},
 "ITI":{"non_isole":0.31,"ITI":0.08,"ITE":0.71,"ITI_ITE":0.08},
 "ITE":{"non_isole":0.49,"ITI":0.48,"ITE":0.64,"ITI_ITE":0.48},
 "ITR":{"non_isole":0.35,"ITI":0.1,"ITE":0.45,"ITI_ITE":0.1},
 "ITI_ITE":{"non_isole":0.31,"ITI":0.08,"ITE":0.45,"ITI_ITE":0.08},
}
_KPI = {"non_isole":0.86,"ITI":0.92,"ITE":0.13,"ITR":0.24,"ITI_ITE":0.13}
_KPH = {  # liaison plancher haut/mur : [isolation mur][isolation plancher haut]
 "non_isole":{"non_isole":0.3,"ITI":0.83,"ITE":0.4,"ITI_ITE":0.4},
 "ITI":{"non_isole":0.27,"ITI":0.07,"ITE":0.75,"ITI_ITE":0.07},
 "ITE":{"non_isole":0.55,"ITI":0.76,"ITE":0.58,"ITI_ITE":0.58},
 "ITR":{"non_isole":0.4,"ITI":0.3,"ITE":0.48,"ITI_ITE":0.3},
 "ITI_ITE":{"non_isole":0.27,"ITI":0.07,"ITE":0.58,"ITI_ITE":0.07},
}
_KRF = {"non_isole":0.73,"ITI":0.82,"ITE":0.13,"ITR":0.2,"ITI_ITE":0.13}
_KMEN = {  # liaison menuiserie/mur : [isolation mur][position][Lp cm]
 "non_isole":{"nu_ext":{5:0.43,10:0.29},"tunnel":{5:0.31,10:0.19},"nu_int":{5:0.38,10:0.25}},
 "ITI":{"nu_ext":{5:0.22,10:0.18},"tunnel":{5:0.16,10:0.13},"nu_int":{5:0.0,10:0.0}},
 "ITE":{"nu_ext":{5:0.0,10:0.0},"tunnel":{5:0.45,10:0.4},"nu_int":{5:0.9,10:0.8}},
 "ITR":{"nu_ext":{5:0.2,10:0.2},"tunnel":{5:0.2,10:0.2},"nu_int":{5:0.2,10:0.2}},
 "ITI_ITE":{"nu_ext":{5:0.0,10:0.0},"tunnel":{5:0.31,10:0.19},"nu_int":{5:0.0,10:0.0}},
}


def mur_isol_type(mur_isole, materiau):
    """Type d'isolation du mur pour les ponts thermiques (ITI par défaut si isolé)."""
    if "ossature" in (materiau or ""):
        return "ITR"
    return "ITI" if mur_isole else "non_isole"


def calc_ponts_thermiques(mur_isol, pb_isol, ph_isol, perimetre, hsp, nb_niveaux,
                          lmen_total, mur_lourd=True, position_men="tunnel", lp=5):
    """
    Ponts thermiques §3.4 : PT = Σ kψ·l (W/K). Seules les liaisons entre parois LOURDES
    sont comptées. Longueurs : lpb=lph=périmètre, lpi=périmètre·(niv-1), lrf=2·Hsp·niv
    (estimation refends maison individuelle), lmen=Σ périmètres des menuiseries.
    Pas de coefficient b sur les ponts thermiques (§3.4).
    """
    kmen = _KMEN.get(mur_isol, _KMEN["non_isole"]).get(position_men, {}).get(lp, 0.31)
    if not mur_lourd:                       # parois légères : seuls les ponts menuiserie comptent
        return kmen * lmen_total, {"PT_WK": round(kmen * lmen_total, 1), "leger": True}
    lpb = lph = perimetre
    lpi = perimetre * max(nb_niveaux - 1, 0)
    lrf = 2.0 * hsp * max(nb_niveaux, 1)
    kpb = _KPB.get(mur_isol, _KPB["non_isole"]).get(pb_isol, _KPB["non_isole"]["ITE"])
    kpi = _KPI.get(mur_isol, 0.86)
    kph = _KPH.get(mur_isol, _KPH["non_isole"]).get(ph_isol, _KPH["non_isole"]["ITE"])
    krf = _KRF.get(mur_isol, 0.73)
    pt = kpb*lpb + kpi*lpi + kph*lph + krf*lrf + kmen*lmen_total
    detail = {"lpb":round(lpb,1),"lpi":round(lpi,1),"lph":round(lph,1),"lrf":round(lrf,1),
              "lmen":round(lmen_total,1),"kpb":kpb,"kpi":kpi,"kph":kph,"krf":krf,"kmen":kmen,
              "PT_WK":round(pt,1)}
    return pt, detail


# ── §3.2.2 — Ue de remplacement de Upb (terre-plein / vide sanitaire / sous-sol) ──
_UE_VS_SS = {  # vide sanitaire ou sous-sol non chauffé : Ue selon Upb (col) et 2S/P (lig)
 "upb":[3.33,1.43,0.83,0.45,0.41,0.37,0.34,0.31],
 3:[0.45,0.42,0.39,0.36,0.33,0.3,0.28,0.26], 4:[0.43,0.4,0.37,0.34,0.31,0.29,0.27,0.25],
 5:[0.38,0.36,0.34,0.32,0.3,0.28,0.26,0.25], 6:[0.37,0.35,0.33,0.31,0.29,0.27,0.25,0.24],
 7:[0.36,0.34,0.32,0.3,0.28,0.26,0.24,0.23], 8:[0.35,0.33,0.31,0.29,0.27,0.25,0.24,0.22],
 9:[0.34,0.32,0.3,0.28,0.26,0.24,0.23,0.22], 10:[0.33,0.31,0.29,0.27,0.25,0.24,0.22,0.21],
 12:[0.28,0.27,0.26,0.25,0.24,0.22,0.21,0.2], 14:[0.28,0.27,0.26,0.24,0.23,0.21,0.2,0.19],
 16:[0.28,0.27,0.25,0.23,0.21,0.2,0.19,0.18], 18:[0.28,0.26,0.24,0.22,0.2,0.19,0.19,0.18],
 20:[0.24,0.23,0.22,0.21,0.2,0.19,0.18,0.17],
}
_UE_TP = {  # terre-plein (bâtiment avant 2001)
 "upb":[3.4,1.5,0.85,0.59,0.46],
 3:[0.78,0.56,0.43,0.35,0.3], 4:[0.68,0.51,0.4,0.33,0.28], 5:[0.6,0.46,0.38,0.32,0.27],
 6:[0.54,0.43,0.35,0.3,0.26], 7:[0.49,0.39,0.33,0.28,0.25], 8:[0.45,0.37,0.31,0.27,0.24],
 9:[0.42,0.34,0.29,0.26,0.23], 10:[0.39,0.32,0.28,0.24,0.22], 12:[0.35,0.29,0.25,0.22,0.2],
 14:[0.31,0.26,0.23,0.2,0.19], 16:[0.28,0.24,0.21,0.19,0.17], 18:[0.26,0.22,0.2,0.18,0.16],
 20:[0.24,0.21,0.18,0.17,0.15],
}


def _interp_ue(table, upb, deux_s_p):
    keys = sorted(k for k in table if isinstance(k, int))
    sp = min(keys, key=lambda k: abs(k - deux_s_p))
    row, upbs = table[sp], table["upb"]
    if upb >= upbs[0]:
        return row[0]
    if upb <= upbs[-1]:
        return row[-1]
    for i in range(len(upbs) - 1):
        if upbs[i] >= upb >= upbs[i + 1]:
            f = (upb - upbs[i + 1]) / (upbs[i] - upbs[i + 1])
            return row[i + 1] + (row[i] - row[i + 1]) * f
    return row[-1]


def ue_plancher_bas(upb_val, surface, perimetre, type_pb):
    """Ue remplaçant Upb pour plancher sur terre-plein / vide sanitaire / sous-sol (§3.2.2)."""
    deux_s_p = max(3, round(2 * surface / max(perimetre, 1.0)))
    t = (type_pb or "").lower()
    table = _UE_TP if ("terre" in t or "plein" in t) else _UE_VS_SS
    return _interp_ue(table, upb_val, deux_s_p), deux_s_p


# ======================================================================
# 5. GV — DÉPERDITIONS (§3)
# ======================================================================
def calc_gv(parois, ponts_thermiques_WK, renouv_air_WK):
    """GV = Σ b·S·U (parois) + ponts thermiques + renouvellement d'air (W/K)."""
    detail = []
    dp_total = 0.0
    for p in parois:
        dp = p["b"] * p["S"] * p["U"]
        detail.append({**p, "DP_WK": round(dp, 2)})
        dp_total += dp
    gv = dp_total + ponts_thermiques_WK + renouv_air_WK
    detail.append({"nom": "Ponts thermiques", "DP_WK": round(ponts_thermiques_WK, 2)})
    detail.append({"nom": "Renouvellement d'air", "DP_WK": round(renouv_air_WK, 2)})
    return gv, detail


# §4 — débits conventionnels de renouvellement d'air (Qvarepconv) et entrées d'air (Smeaconv)
VENTILATION_CONV = {  # type -> (Qvarepconv m3/h.m², Smeaconv m3/h.m²)
    "ouverture_fenetres":     (1.2, 0.0),
    "naturelle_conduit":      (2.23, 4.0),
    "vmc_sf_auto_avant2012":  (1.50, 2.0),
    "vmc_sf_auto":            (1.32, 2.0),   # après 2012
    "vmc_sf_hygro_a":         (1.16, 2.0),
    "vmc_sf_hygro_b":         (1.09, 1.5),
    "vmc_df":                 (0.26, 0.0),   # double flux avec échangeur après 2012
    "vmc_df_avant2012":       (0.60, 0.0),
    "absente":                (1.2, 0.0),    # assimilée à ouverture des fenêtres
}

# §4 — perméabilité conventionnelle Q4Paconv/m² (maison), par période
def q4pa_conv_m2(periode):
    p = (periode or "").lower()
    if "avant 1948" in p or "1948" in p:
        return 3.3
    if "1974" in p or "1949" in p:
        return 2.2
    if "2005" in p or "1975" in p:
        return 1.9
    if "2012" in p or "2006" in p:
        return 1.3
    return 0.6


def calc_renouv_air(shab, hsp, type_ventilation, surface_deperditive_hors_pb, periode,
                    nb_facades_exposees=4):
    """
    Renouvellement d'air conforme §4 :
      Hvent = 0,34 · Qvarepconv · Sh
      Hperm = 0,34 · Qvinf
        Qvinf = Sh·(e·(n50/20)^(2/3))·(... )  -> simplifié via n50 et coefficients e,f
        n50  = Q4Pa / ((4/50)^(2/3)·Hsp·Sh)
        Q4Pa = Q4Paconv/m²·Sdep + 0,45·Smeaconv·Sh
    Retourne (DR_total_WK, detail).
    """
    qvarep, smea = VENTILATION_CONV.get(type_ventilation, (1.2, 0.0))
    hvent = 0.34 * qvarep * shab

    # Infiltration (§4)
    q4pa = q4pa_conv_m2(periode) * surface_deperditive_hors_pb + 0.45 * smea * shab
    vol = max(hsp * shab, 1.0)
    n50 = q4pa / (((4.0/50.0) ** (2.0/3.0)) * vol)
    e, f = (0.07, 15.0) if nb_facades_exposees >= 2 else (0.02, 20.0)
    # Débit d'infiltration conventionnel (§4) :
    #   Qvinf = Vol·n50·e / (1 + (f/e)·((Qvasouf-Qvarep)/(Vol·n50))²)
    # En ventilation résidentielle équilibrée (naturelle, SF, DF) Qvasouf ≈ Qvarep,
    # le second terme s'annule -> Qvinf ≈ Vol·n50·e.
    qvasouf_tot = qvarep * shab   # m3/h (équilibré : soufflage ≈ reprise)
    qvarep_tot = qvarep * shab
    denom = 1.0 + (f / e) * ((qvasouf_tot - qvarep_tot) / max(vol * n50, 1e-6)) ** 2
    qvinf = max(vol * n50 * e / denom, 0.0)
    hperm = 0.34 * qvinf

    dr = hvent + hperm
    detail = {"type": type_ventilation, "Qvarepconv": qvarep, "Smeaconv": smea,
              "Hvent_WK": round(hvent, 1), "Q4Pa": round(q4pa, 1), "n50": round(n50, 2),
              "Hperm_WK": round(hperm, 1), "DR_WK": round(dr, 1)}
    return dr, detail


# ======================================================================
# 6. SURFACE SUD ÉQUIVALENTE (§6.2) ET BESOIN DE CHAUFFAGE (§2, §6)
# ======================================================================
def calc_sse_mensuel(baies, zone, fe=0.9):
    """
    Ssej = Σ Ai·Swi·Fei·C1(orientation,mois)  (§6.2). Les portes ne comptent pas.
    baies : liste {area, sw, orientation}. fe : facteur d'ensoleillement (masques),
            0,9 par défaut faute de données de masques.
    """
    c1z = C1_VERT.get(zone, C1_VERT["H1a"])
    sse = [0.0]*12
    for b in baies:
        orient = (b.get("orientation") or "sud").lower()
        if orient not in c1z:
            orient = "sud"
        c1 = c1z[orient]
        area = b.get("S", b.get("area", 0.0))
        sw = b.get("sw", 0.5)
        for j in range(12):
            sse[j] += area * sw * fe * c1[j]
    return sse


def calc_besoin_chauffage(gv, shab, nadeq, zone, sse_mensuel, dh, nref, esud, inertie="moyenne"):
    """
    Besoin mensuel de chauffage (kWh) par sommation (§2, §6) :
      Xj = (Asj + Aij)/(GV·DHj) ; Fj = (Xj - Xj^n)/(1 - Xj^n)
      Asj = 1000·Ssej·Ej ; Aij = [(3,18+0,34)·Sh + 90·(132/168)·Nadeq]·Nrefj
      BVj = GV·(1 - Fj) ; Bch_j = BVj·DHj/1000
    """
    exp = EXP_INERTIE.get(inertie, 2.9)
    besoin_total_Wh = 0.0
    detail = []
    for j in range(12):
        DHj = dh[j]
        if DHj <= 0:
            detail.append({"mois": MOIS[j], "DH": 0, "F": 0, "besoin_kWh": 0})
            continue
        Asj = 1000.0 * sse_mensuel[j] * esud[j]
        Aij = (A_INTERNE_SURF*shab + A_OCCUP_W*PONDERATION_OCCUP*nadeq) * nref[j]
        Xj = (Asj + Aij) / (gv * DHj)
        if Xj >= 1:
            Fj = 1.0
        else:
            Fj = (Xj - Xj**exp) / (1 - Xj**exp)
        BVj = gv * (1 - Fj)
        besoin_j = BVj * DHj
        besoin_total_Wh += besoin_j
        detail.append({"mois": MOIS[j], "DH": DHj, "X": round(Xj, 3), "F": round(Fj, 3),
                       "Asj_kWh": round(Asj/1000, 1), "Aij_kWh": round(Aij/1000, 1),
                       "besoin_kWh": round(besoin_j/1000, 1)})
    return besoin_total_Wh/1000.0, detail


# §8 — facteur d'intermittence INT = I0 / (1 + 0,1·(G-1)), G = GV/(Hsp·Sh)
# Table I0 (maison individuelle, chauffage individuel) — extraits §8
_I0_MAISON = {
    # (chauffage, regulation, emetteur, equip_intermittence) -> I0   [inertie lourde]
    ("central","piece","radiateur","absent"):0.90,
    ("central","piece","radiateur","central_min"):0.89,
    ("central","piece","radiateur","piece_min"):0.87,
    ("central","globale","radiateur","absent"):0.93,
    ("central","piece","plancher","absent"):0.92,
    ("divise","piece","convecteur","absent"):0.86,
    ("divise","piece","convecteur","piece_min"):0.80,
}
_I0_MAISON_LEGER = {  # mêmes clés, inertie légère/moyenne (valeurs un peu plus basses)
    ("central","piece","radiateur","absent"):0.88,
    ("central","piece","radiateur","central_min"):0.87,
    ("central","piece","radiateur","piece_min"):0.85,
    ("central","globale","radiateur","absent"):0.91,
    ("central","piece","plancher","absent"):0.90,
    ("divise","piece","convecteur","absent"):0.84,
    ("divise","piece","convecteur","piece_min"):0.77,
}


def calc_intermittence(gv, hsp, shab, type_chauffage="central", regulation="piece",
                       emetteur="radiateur", equip="absent", inertie="lourde"):
    """INT (§8). type_chauffage: central/divise ; regulation: piece/globale."""
    table = _I0_MAISON if inertie in ("lourde", "tres_lourde") else _I0_MAISON_LEGER
    i0 = table.get((type_chauffage, regulation, emetteur, equip))
    if i0 is None:
        i0 = 0.90 if inertie in ("lourde", "tres_lourde") else 0.88
    g = gv / max(hsp*shab, 1.0)
    INT = i0 / (1 + 0.1*(g - 1))
    return INT, {"I0": i0, "G": round(g, 3), "INT": round(INT, 3)}


# ======================================================================
# 7. ECS (§11)
# ======================================================================
def calc_besoin_ecs(nadeq, zone, altitude_m=0):
    """Becs_j = 1,163·Nadeq·56·(40 - Tefs_j)·njj (Wh), comportement conventionnel (§11.1)."""
    tefs = tefs_zone(zone, altitude_m)
    becs_Wh = 0.0
    detail = []
    for j in range(12):
        b = 1.163 * nadeq * 56.0 * (40.0 - tefs[j]) * NJJ[j]
        b = max(b, 0.0)
        becs_Wh += b
        detail.append({"mois": MOIS[j], "Tefs": tefs[j], "besoin_ecs_kWh": round(b/1000, 1)})
    return becs_Wh/1000.0, detail


# ======================================================================
# 8. RENDEMENTS & CONSOMMATIONS (§9, §12, §13, §14, §16)
# ======================================================================
# ── §12.4.2 — SCOP conventionnel des PAC (valeurs par défaut tabulées) ──
def _band_pac(annee_install):
    """Bande d'ancienneté PAC eau (4 classes) à partir de l'année d'installation."""
    try:
        y = int(str(annee_install)[:4])
    except (TypeError, ValueError):
        return "2017+"            # défaut : installation récente
    if y < 2008:
        return "<2008"
    if y <= 2014:
        return "2008-2014"
    if y <= 2016:
        return "2015-2016"
    return "2017+"


_SCOP = {  # type -> émetteur('plancher'/'autres') -> bande_zone('H1H2'/'H3') -> {band: SCOP}
 "air_eau": {
   "autres":   {"H1H2":{"<2008":2.2,"2008-2014":2.4,"2015-2016":2.6,"2017+":2.8},
                "H3":  {"<2008":2.5,"2008-2014":2.8,"2015-2016":3.0,"2017+":3.2}},
   "plancher": {"H1H2":{"<2008":2.4,"2008-2014":2.6,"2015-2016":2.9,"2017+":3.2},
                "H3":  {"<2008":2.9,"2008-2014":3.1,"2015-2016":3.5,"2017+":3.8}}},
 "eau_eau": {
   "autres":   {"H1H2":{"<2008":2.2,"2008-2014":2.4,"2015-2016":2.7,"2017+":3.0},
                "H3":  {"<2008":2.5,"2008-2014":2.8,"2015-2016":3.1,"2017+":3.5}},
   "plancher": {"H1H2":{"<2008":2.4,"2008-2014":2.6,"2015-2016":3.0,"2017+":3.3},
                "H3":  {"<2008":2.9,"2008-2014":3.1,"2015-2016":3.6,"2017+":4.0}}},
}
# PAC Air/Air : 3 bandes (<2008, 2008-2014, 2015+)
_SCOP_AIR_AIR = {"H1H2":{"<2008":2.2,"2008-2014":2.3,"2015+":3.0},
                 "H3":  {"<2008":2.4,"2008-2014":2.6,"2015+":3.3}}


def scop_pac(type_pac, emetteur="radiateur", zone="H1a", annee_install=None):
    """SCOP par défaut (§12.4.2) selon type de PAC, émetteur, zone et année d'installation."""
    bz = "H3" if str(zone).startswith("H3") else "H1H2"
    if "air_air" in type_pac:
        b = _band_pac(annee_install)
        b = "2015+" if b in ("2015-2016", "2017+") else b
        return _SCOP_AIR_AIR[bz][b]
    if "eau_eau" in type_pac or "glycol" in type_pac or "geo" in type_pac:
        t = "eau_eau"
    else:
        t = "air_eau"   # défaut air/eau
    em = "plancher" if emetteur == "plancher" else "autres"
    return _SCOP[t][em][bz][_band_pac(annee_install)]


# ── §14.2 — COP des chauffe-eau thermodynamiques / PAC double service ──
def _band_cet(annee_install):
    try:
        y = int(str(annee_install)[:4])
    except (TypeError, ValueError):
        return "2015+"
    if y < 2010:
        return "<2010"
    if y <= 2014:
        return "2010-2014"
    return "2015+"


_COP_CET = {  # type -> bande_zone -> {band: COP}
 "air_exterieur": {"H1H2":{"<2010":2.0,"2010-2014":2.2,"2015+":2.5},
                   "H3":  {"<2010":2.3,"2010-2014":2.5,"2015+":2.8}},
 "air_extrait":   {"H1H2":{"<2010":2.3,"2010-2014":2.5,"2015+":2.8},
                   "H3":  {"<2010":2.3,"2010-2014":2.5,"2015+":2.9}},
 "double_service":{"H1H2":{"<2010":2.0,"2010-2014":2.1,"2015+":2.3},
                   "H3":  {"<2010":2.3,"2010-2014":2.4,"2015+":2.6}},
}


def cop_cet(type_cet="air_exterieur", zone="H1a", annee_install=None):
    bz = "H3" if str(zone).startswith("H3") else "H1H2"
    return _COP_CET.get(type_cet, _COP_CET["air_exterieur"])[bz][_band_cet(annee_install)]


# ── §11.6 — pertes et rendement de stockage des ballons d'ECS ──
def _cr_ballon(vs, categorie="inconnue"):
    """Coefficient de perte Cr (Wh/l.°C.jour) selon volume et catégorie (§11.6.2)."""
    tranche = 0 if vs <= 100 else (1 if vs <= 200 else (2 if vs <= 300 else 3))
    tables = {
        "horizontal":[0.39,0.33,0.30,0.30],
        "inconnue":  [0.32,0.23,0.22,0.22],
        "B":         [0.27,0.22,0.20,0.18],
        "C":         [0.25,0.20,0.18,0.16],
    }
    return tables.get(categorie, tables["inconnue"])[tranche]


def rs_ballon_electrique(becs_Wh, vs, rd, categorie="inconnue"):
    """Rs d'un ballon électrique (§11.6.2/§11.6.3)."""
    qgw = 8592 * (45.0/24.0) * vs * _cr_ballon(vs, categorie)   # pertes de stockage (Wh)
    if categorie == "C":
        rs = 1.08 / (1 + qgw*rd/max(becs_Wh, 1.0))
    else:
        rs = 1.0 / (1 + qgw*rd/max(becs_Wh, 1.0))
    return rs, qgw


def volume_ballon_defaut(nadeq):
    """Volume de ballon ECS par défaut (litres), borné, faute de saisie."""
    return max(100.0, min(300.0, 75.0 * nadeq))


def conso_chauffage_EF(besoin_ch_kWh, rendements, INT):
    """Cch = Bch · Ich · INT  (§9.1.2). rendements = {gen, emission, distribution, regulation}."""
    r = rendements
    ich = 1.0 / (r["gen"] * r["emission"] * r["distribution"] * r["regulation"])
    return besoin_ch_kWh * ich * INT


def conso_ecs_EF(besoin_ecs_kWh, ecs_system, nadeq, zone):
    """
    Consommation ECS  Cecs = Becs · Iecs  (§11.2), Iecs selon le système réel :
      - ballon électrique : Iecs = 1/(Rg·Rd·Rs), Rg=1 (effet joule §12.4.1),
        Rs via pertes de stockage §11.6.2/3, Rd §11.5.1.
      - CET / PAC double service : Iecs = 1/(Rd·COP) — perf du ballon incluse dans le COP (§14.2).
      - chaudière mixte combustion : Rg·Rs via §14.1.2 (Rpn, QP0, Qg,w).
      - réseau de chaleur : Rg·Rs = 0,9 (isolé) / 0,75 (§14.3).
    Retourne (Cecs_kWh, detail).
    """
    becs_Wh = besoin_ecs_kWh * 1000.0
    fam = ecs_system.get("famille", "ballon_elec")
    rd = ecs_system.get("rd", 0.87)          # §11.5.1 individuel, non contigu par défaut
    annee = ecs_system.get("annee")
    if fam in ("cet", "thermo"):
        cop = ecs_system.get("cop") or cop_cet(ecs_system.get("type_cet", "air_exterieur"), zone, annee)
        iecs = 1.0/(rd*cop); detail = {"famille":fam,"COP":cop,"Rd":rd,"Iecs":round(iecs,3)}
    elif fam == "pac_double_service":
        cop = ecs_system.get("cop") or cop_cet("double_service", zone, annee)
        iecs = 1.0/(rd*cop); detail = {"famille":fam,"COP":cop,"Rd":rd,"Iecs":round(iecs,3)}
    elif fam == "reseau":
        rgrs = 0.9 if ecs_system.get("isole", True) else 0.75
        iecs = 1.0/(rd*rgrs); detail = {"famille":fam,"RgRs":rgrs,"Rd":rd,"Iecs":round(iecs,3)}
    elif fam.startswith("chaudiere"):
        rpn = ecs_system.get("rpn", 0.84); pn = ecs_system.get("pn", 24000.0)
        vs = ecs_system.get("vs") or volume_ballon_defaut(nadeq)
        qp0 = 1.5*pn/100.0
        qgw = 67662 * vs**0.55 if ecs_system.get("stockage", True) else 0.0
        rgrs = 1.0/(1.0/rpn + (1790*qp0 + qgw)/max(becs_Wh, 1.0))   # veilleuse=0 (combustion étanche)
        iecs = 1.0/(rd*rgrs); detail = {"famille":fam,"Rpn":rpn,"RgRs":round(rgrs,3),"Rd":rd,"Iecs":round(iecs,3)}
    else:  # ballon électrique (effet joule) — défaut
        vs = ecs_system.get("vs") or volume_ballon_defaut(nadeq)
        cat = ecs_system.get("categorie", "inconnue")
        rs, qgw = rs_ballon_electrique(becs_Wh, vs, rd, cat)
        iecs = 1.0/(1.0*rd*rs)
        detail = {"famille":"ballon_elec","Vs_L":round(vs),"Rd":rd,"Rs":round(rs,3),
                  "Qg_w_kWh":round(qgw/1000,1),"Iecs":round(iecs,3)}
    return besoin_ecs_kWh*iecs, detail


def conso_eclairage_EF(shab, zone):
    """Cecl = Σ_j (C·Pecl·Nhj)/1000, C=0,9, Pecl=1,4 W/m² (§16.1)."""
    nh = NH_ECL_JOUR.get(zone, NH_ECL_JOUR["H1a"])
    total = 0.0
    for j in range(12):
        nhj = nh[j] * NJJ[j]            # heures d'éclairage sur le mois
        total += 0.9 * 1.4 * nhj / 1000.0
    return total * shab


def conso_auxiliaires_EF(famille_chauffage, type_ventilation):
    """Auxiliaires de ventilation + génération (forfaits §15, simplifiés)."""
    aux_vmc = {"vmc_sf_auto":80,"vmc_sf_auto_avant2012":80,"vmc_sf_hygro_a":80,
               "vmc_sf_hygro_b":80,"vmc_df":250,"vmc_df_avant2012":250,
               "naturelle_conduit":0,"ouverture_fenetres":0,"absente":0}
    aux = aux_vmc.get(type_ventilation, 0)
    if famille_chauffage == "pac":
        aux += 300
    elif famille_chauffage in ("chaudiere_gaz","chaudiere_fioul","chaudiere_bois"):
        aux += 150
    return aux


def synthese_energetique(conso_par_vecteur_EF, shab, coef_ep_elec=2.3):
    """EF, EP, CO2 totaux + ratios + étiquettes (double seuil, plus défavorable)."""
    fep = facteurs_ep(coef_ep_elec)
    ef_total = sum(conso_par_vecteur_EF.values())
    ep_total = sum(conso_par_vecteur_EF[e]*fep.get(e,1.0) for e in conso_par_vecteur_EF)
    co2_total = sum(conso_par_vecteur_EF[e]*FACTEUR_CO2.get(e,0.0) for e in conso_par_vecteur_EF)
    cep, cef, eges = ep_total/shab, ef_total/shab, co2_total/shab
    classe_e = _classe(cep, SEUILS_ENERGIE)
    classe_c = _classe(eges, SEUILS_CLIMAT)
    ordre = "ABCDEFG"
    classe_finale = classe_e if ordre.index(classe_e) >= ordre.index(classe_c) else classe_c
    return {
        "EF_total_kWh": round(ef_total), "EP_total_kWh": round(ep_total),
        "CO2_total_kg": round(co2_total),
        "CEF": round(cef,1), "CEP": round(cep,1), "EGES": round(eges,1),
        "classe_energie": classe_e, "classe_climat": classe_c, "classe_finale": classe_finale,
        "coef_ep_elec": coef_ep_elec,
    }


# ======================================================================
# 9. ADAPTATEUR JSON — lecture des VRAIES données d'audit
# ======================================================================
TYPES_EXCLUS_SHAB = {"SOUS_SOL","GARAGE","CAVE","LOCAL_TECHNIQUE","COMBLES_PERDUS",
                     "BUANDERIE","CELLIER","DEBARRAS"}
TYPES_HABITABLES = {"CHAMBRE","SALLE_DE_BAINS","CUISINE","SEJOUR","SALON","SALLE_A_MANGER",
                    "BUREAU","DEGAGEMENT","COULOIR","WC","ENTREE","ESCALIER","MEZZANINE","DRESSING"}

# Mapping catégorie générateur audit (bloc_7) -> (famille moteur, vecteur énergie)
GEN_MAP = {
    "pac_air_eau":("pac_air_eau","electricite"), "pac_air_air":("pac_air_air","electricite"),
    "pac_eau_eau":("pac_eau_eau","electricite"), "pac_geothermique":("pac_eau_eau","electricite"),
    "chaudiere_gaz":("chaudiere_gaz","gaz"), "chaudiere_condensation_gaz":("chaudiere_gaz","gaz"),
    "chaudiere_fioul":("chaudiere_fioul","fioul"), "chaudiere_bois":("chaudiere_bois","bois"),
    "chaudiere_granules":("chaudiere_bois","granules"),
    "radiateur_electrique":("electrique","electricite"),
    "convecteur_electrique":("electrique","electricite"),
    "poele_bois":("poele_bois","bois"), "insert_bois":("poele_bois","bois"),
}
# Mapping catégorie producteur ECS audit (bloc_8) -> (famille moteur, vecteur énergie)
ECS_MAP = {
    "cumulus_electrique":("ballon_elec","electricite"), "ballon_electrique":("ballon_elec","electricite"),
    "chauffe_eau_electrique":("ballon_elec","electricite"), "ballon_ecs_electrique":("ballon_elec","electricite"),
    "chauffe_eau_thermodynamique":("cet","electricite"), "ballon_thermodynamique":("cet","electricite"),
    "cet":("cet","electricite"), "chauffe_eau_gaz":("chaudiere_gaz","gaz"),
    "accumulateur_gaz":("chaudiere_gaz","gaz"), "chaudiere_mixte":("chaudiere_gaz","gaz"),
    "ballon_solaire":("cet","electricite"),
}
VENT_MAP = {
    "ventilation_absente_fenetres_uniquement":"ouverture_fenetres",
    "ventilation_naturelle_organisee":"naturelle_conduit",
    "ventilation_naturelle":"naturelle_conduit",
    "vmc_simple_flux_autoreglable":"vmc_sf_auto",
    "vmc_simple_flux_hygroreglable":"vmc_sf_hygro_b",
    "vmc_double_flux":"vmc_df",
}
_ORIENT_FACADE = {"avant":"sud","arriere":"nord","gauche":"ouest","droite":"est",
                  "sud":"sud","nord":"nord","ouest":"ouest","est":"est",
                  "sud-ouest":"ouest","sud-est":"est","nord-ouest":"ouest","nord-est":"est"}


def _ana_content(row):
    """Renvoie le content de la 1re analyse d'une ligne exterieur/interieur, ou {}."""
    for a in (row.get("analyses") or []):
        c = a.get("content")
        if isinstance(c, dict):
            return c
    return {}


def adapter_json(chemin_ou_dict):
    """Lit le JSON de l'appli d'audit et renvoie (entrees_moteur, alertes)."""
    if isinstance(chemin_ou_dict, str):
        with open(chemin_ou_dict, encoding="utf-8") as fh:
            d = json.load(fh)
    else:
        d = chemin_ou_dict
    data = d.get("data", d)
    audit = data["audit"]
    alertes = []

    # ── Localisation / climat ──
    cp = str(audit.get("client_postal_code", "")).strip()
    dept = cp[:2] if len(cp) >= 2 else None
    if dept == "20":
        dept = "2A"
    annee = str(audit.get("construction_year", "")).strip()

    # ── SHAB (filtrage habitable + chauffé, véranda/locaux exclus) ──
    pieces = data.get("interieurs", [])
    shab = 0.0
    shab_h, vol_h = 0.0, 0.0   # pour estimer une HSP robuste (ratios plausibles only)
    pieces_comptees, pieces_exclues = [], []
    for p in pieces:
        typ = (p.get("type") or "").upper()
        nom = (p.get("name") or "").lower()
        area = p.get("area") or 0.0
        vol = p.get("volume") or 0.0
        heat = p.get("has_heating", False)
        est_veranda = "veranda" in nom or "véranda" in nom
        if typ in TYPES_EXCLUS_SHAB or est_veranda:
            pieces_exclues.append((p.get("name"), typ, area))
            if est_veranda:
                alertes.append(f"'{p.get('name')}' traitée comme VÉRANDA (espace tampon "
                               f"solarisé non chauffé), exclue de la SHAB (§6.3).")
            elif heat:
                alertes.append(f"Pièce '{p.get('name')}' ({typ}) marquée chauffée mais exclue "
                               f"de la SHAB (local non habitable). Surface {area} m² non comptée.")
            continue
        if typ in TYPES_HABITABLES or heat:
            shab += area
            pieces_comptees.append((p.get("name"), typ, area))
            if area > 0 and 2.0 <= (vol/area if vol else 0) <= 3.6:
                shab_h += area; vol_h += vol      # ratio plausible -> sert à la HSP

    # HSP robuste : moyenne sur les pièces à ratio plausible, bornée, défaut selon époque
    if shab_h > 0:
        hsp = round(max(2.3, min(3.0, vol_h/shab_h)), 2)
    else:
        hsp = 2.6 if "avant 1948" in annee.lower() else 2.5
    volume = round(shab * hsp, 2)

    # ── Façades : surfaces opaques & ouvertures MESURÉES + matériau + b + orientation ──
    facades = data.get("exterieurs", [])
    murs, baies, portes = [], [], []
    surf_opaque_tot = surf_ouvr_tot = 0.0
    perimetre = 0.0
    materiau_dominant = None
    surf_anciennes = surf_total_murs = 0.0
    for f in facades:
        content = _ana_content(f)
        orient_f = (f.get("facade_orientation") or "").lower()
        # surfaces mesurées (bloc_3_surfaces)
        dims = (content.get("bloc_3_surfaces") or {}).get("dimensions_facades") or {}
        s_opaque = s_ouvr = 0.0
        longueur = 0.0
        for _, fd in dims.items():
            s_opaque += fd.get("surface_opaque_m2") or 0.0
            s_ouvr += fd.get("surface_ouvertures_m2") or 0.0
            longueur = max(longueur, fd.get("longueur_m") or 0.0)
        perimetre += longueur
        if s_opaque == 0 and (f.get("area") or 0) > 0:
            s_opaque = f.get("area")     # repli : surface brute déclarée
        # mur (bloc_5A) : matériau, isolation, b, orientation
        mz = ((content.get("bloc_5A_murs") or {}).get("murs_zones") or [])
        b = 1.0; isole = False; mat = "pierre"; orient_m = orient_f
        if mz:
            z0 = mz[0]
            bval = z0.get("coefficient_b")
            if isinstance(bval, (int, float)):
                b = float(bval)
            isole = bool(((z0.get("isolation") or {}).get("presente")))
            cat = (z0.get("categorie_D1") or "").lower()
            if "pierre" in cat:
                mat = "pierre"
            elif "maconnerie" in cat or "brique_pleine" in cat or "lourde" in cat:
                mat = "maconnerie_lourde"
            elif "beton" in cat:
                mat = "beton"
            elif "brique_creuse" in cat:
                mat = "brique_creuse"
            elif "ossature" in cat or "bois" in cat:
                mat = "ossature_bois"
            ov = z0.get("orientation")
            if isinstance(ov, dict):
                orient_m = (ov.get("valeur") or orient_m)
            elif isinstance(ov, str):
                orient_m = ov
        # coefficient b : mitoyenneté non accessible = 0,95 ; on respecte le b déclaré sinon
        if b == 0.0 and f.get("is_mitoyen"):
            b = 0.95
        u_mur, note_mur = umur(mat, isole, annee)
        murs.append({"nom": f"Mur {orient_f or '?'}", "type": "murs", "U": u_mur,
                     "S": round(s_opaque, 2), "b": b, "orientation": _ORIENT_FACADE.get(orient_m, "sud"),
                     "materiau": mat, "isole": isole, "note": note_mur})
        surf_opaque_tot += s_opaque
        surf_total_murs += s_opaque
        if mat in ("pierre", "maconnerie_lourde"):
            surf_anciennes += s_opaque
            materiau_dominant = materiau_dominant or mat

        # menuiseries (bloc_6) : vitrage, châssis, dimensions, orientation
        mens = ((content.get("bloc_6_menuiseries") or {}).get("menuiseries") or [])
        # surface de baies mesurée de la façade = surface_ouvertures ; on la ventile par menuiserie
        aire_decl = 0.0
        infos = []
        for m in mens:
            cat = (m.get("categorie_D1") or "").lower()
            q = m.get("qualifiants_D18") or {}
            tv = q.get("type_vitrage")
            if isinstance(tv, dict):
                tv = tv.get("valeur")
            chassis = q.get("materiau_chassis") or "bois"
            dim = m.get("dimensions_unite_cm") or {}
            count = m.get("count") or 1
            a_u = (dim.get("hauteur", 0)/100.0) * (dim.get("largeur", 0)/100.0) * count
            orient = (m.get("orientation") or orient_m or "sud")
            infos.append({"cat": cat, "tv": tv, "chassis": chassis, "aire": a_u,
                          "orient": _ORIENT_FACADE.get(str(orient).lower(), "sud")})
            aire_decl += a_u
        # recale les aires individuelles sur la surface mesurée de la façade
        scale = (s_ouvr/aire_decl) if (aire_decl > 0 and s_ouvr > 0) else 1.0
        for it in infos:
            a = it["aire"]*scale if scale != 1.0 else (it["aire"] or 0.0)
            recent = "avant 1948" not in annee.lower()
            if "porte" in it["cat"]:
                u = uporte(it["chassis"], it["tv"])
                portes.append({"nom": "Porte", "type": "porte", "U": u, "S": round(max(a, 1.5), 2),
                               "b": b, "orientation": it["orient"]})
            else:
                ug = ug_vitrage(it["tv"], recent=("avant 1948" not in annee.lower()))
                u = uw_fenetre(it["chassis"], ug)
                sw = sw_baie(it["chassis"], it["tv"])
                if a <= 0:
                    a = s_ouvr/max(len([x for x in infos if "porte" not in x["cat"]]), 1)
                baies.append({"nom": "Baie", "type": "menuiserie", "U": u, "S": round(a, 2),
                              "b": b, "orientation": it["orient"], "sw": sw, "ug": ug})
        surf_ouvr_tot += s_ouvr

    inertie_lourde_anc = (surf_total_murs > 0 and surf_anciennes >= 0.5*surf_total_murs
                          and "avant 1948" in annee.lower())

    # Nombre de niveaux chauffés (estimation) + périmètre (depuis longueurs de façades)
    noms = " ".join((p.get("name") or "").lower() for p in pieces)
    nb_niveaux = 2 if ("étage" in noms or "etage" in noms or "escalier" in noms or shab > 60) else 1
    if perimetre <= 0:
        perimetre = 4.0 * (shab / max(nb_niveaux, 1)) ** 0.5

    # ── Générateur de chauffage réellement observé (bloc_7) ──
    generateur = None
    for p in pieces:
        content = _ana_content(p)
        for g in ((content.get("bloc_7_chauffage") or {}).get("generateurs_dans_la_piece") or []):
            cat = (g.get("categorie_D1") or "").lower()
            if cat in GEN_MAP:
                q = g.get("qualifiants_D18") or {}
                generateur = {"categorie": cat, "marque": q.get("marque"), "annee": q.get("annee"),
                              "famille": GEN_MAP[cat][0], "energie": GEN_MAP[cat][1]}
                break
        if generateur:
            break
    # émetteurs : type (intermittence + Re) + présence de robinets thermostatiques (Rr)
    emetteur = "radiateur"; robinet_thermo = False
    for p in pieces:
        content = _ana_content(p)
        for e in ((content.get("bloc_7_chauffage") or {}).get("emetteurs_dans_la_piece") or []):
            c = (e.get("categorie_D1") or "").lower()
            if "plancher" in c:
                emetteur = "plancher"
            elif "convecteur" in c or "electrique" in c:
                emetteur = "convecteur"
            q = e.get("qualifiants_D18") or {}
            if q.get("robinet_thermo") is True or q.get("robinet_thermostatique") is True:
                robinet_thermo = True

    # ── ECS réellement observée (bloc_8) ──
    ecs = None
    for p in pieces:
        content = _ana_content(p)
        b8 = content.get("bloc_8_ECS") or {}
        prods = (b8.get("production_dans_la_piece") or []) + (
                 [b8.get("stockage_dans_la_piece")] if b8.get("stockage_dans_la_piece") else [])
        for pr in prods:
            if not isinstance(pr, dict):
                continue
            c = (pr.get("categorie_D1") or "").lower()
            if c in ECS_MAP:
                fam, ener = ECS_MAP[c]
                ecs = {"famille":fam, "energie":ener, "rd":0.87, "categorie":"inconnue",
                       "annee":(pr.get("qualifiants_D18") or {}).get("annee")}
                break
        if ecs:
            break

    # ── Ventilation dominante (bloc_9) ──
    vent_counts = {}
    for p in pieces:
        content = _ana_content(p)
        t = ((content.get("bloc_9_ventilation") or {}).get("type_principal_observe"))
        if t:
            vent_counts[t] = vent_counts.get(t, 0) + 1
    vent_type = "ouverture_fenetres"
    if vent_counts:
        dom = max(vent_counts, key=vent_counts.get)
        vent_type = VENT_MAP.get(dom, "ouverture_fenetres")

    # ── Plancher bas / haut (type + isolation) ──
    type_pb = (audit.get("type_plancher_bas") or "")
    pb_sur_lnc = "non chauff" in type_pb.lower() or "local" in type_pb.lower()

    entrees = {
        "identite": {
            "titre": audit.get("title"),
            "client": f"{audit.get('client_firstname','')} {audit.get('client_lastname','')}".strip(),
            "adresse": audit.get("client_address"), "cp": cp, "ville": audit.get("client_city"),
            "departement": dept, "type_bien": audit.get("building_type"),
            "detail": audit.get("building_type_detail"),
        },
        "construction_year": annee, "shab": round(shab, 2), "volume": round(volume, 2),
        "hsp": hsp, "perimetre": round(perimetre, 1), "nb_niveaux": nb_niveaux,
        "inertie_lourde_ancienne": inertie_lourde_anc, "materiau_mur": materiau_dominant,
        "pieces_comptees": pieces_comptees, "pieces_exclues": pieces_exclues,
        "murs": murs, "baies": baies, "portes": portes,
        "surface_opaque_murs": round(surf_opaque_tot, 1), "surface_ouvertures": round(surf_ouvr_tot, 1),
        "generateur": generateur, "emetteur": emetteur, "robinet_thermo": robinet_thermo,
        "ventilation": vent_type, "ecs": ecs,
        "type_plancher_bas": type_pb, "pb_sur_lnc": pb_sur_lnc,
    }
    if generateur:
        alertes.append(f"Générateur lu depuis l'audit : {generateur['categorie']} "
                       f"(marque {generateur.get('marque') or '?'}, année {generateur.get('annee') or '?'}) "
                       f"→ famille '{generateur['famille']}', vecteur '{generateur['energie']}'.")
    else:
        alertes.append("Aucun générateur exploitable dans bloc_7 : hypothèse par défaut à confirmer.")
    if ecs:
        alertes.append(f"ECS lue depuis l'audit (bloc_8) : {ecs['famille']} ({ecs['energie']}).")
    elif generateur and generateur["famille"].startswith("pac"):
        alertes.append("ECS non identifiée dans bloc_8 : hypothèse ballon électrique (conservatrice). "
                       "Si la PAC assure aussi l'ECS (PAC double service), le préciser pour affiner "
                       "(Iecs=1/(Rd·COP), COP≈2,3 → conso ECS bien plus basse).")
    else:
        alertes.append("ECS non identifiée dans bloc_8 : hypothèse ballon électrique par défaut.")
    return entrees, alertes


# ======================================================================
# 10. CONSTRUCTION DU MODÈLE BÂTIMENT
# ======================================================================
# Rendements chauffage par défaut (§12.1 Re, §12.2 Rd, §12.3 Rr ; Rg combustion simplifié §13.2)
REND_CHAUFFAGE = {
    "chaudiere_gaz":   {"gen":0.90,"emission":0.95,"distribution":0.91,"regulation":0.90},
    "chaudiere_fioul": {"gen":0.88,"emission":0.95,"distribution":0.91,"regulation":0.90},
    "chaudiere_bois":  {"gen":0.75,"emission":0.95,"distribution":0.91,"regulation":0.90},
    "poele_bois":      {"gen":0.72,"emission":0.95,"distribution":1.0,"regulation":0.80},
    "electrique":      {"gen":1.0,"emission":0.97,"distribution":1.0,"regulation":0.99},  # effet joule
}


def construire_batiment(entrees, generateur_force=None, ecs_force=None, altitude_m=0):
    """Construit le modèle bâtiment à partir des entrées adaptées (vraies données)."""
    zone = zone_from_dept(entrees["identite"]["departement"]) or "H1a"
    shab = entrees["shab"]; hsp = entrees["hsp"]; annee = entrees["construction_year"]
    notes = []

    # Parois opaques
    parois = list(entrees["murs"]) + list(entrees["portes"])
    nb_niveaux = entrees.get("nb_niveaux", 1)
    perim = entrees.get("perimetre") or 4.0 * (shab / max(nb_niveaux, 1)) ** 0.5
    emprise = shab / max(nb_niveaux, 1)        # emprise au sol ≈ SHAB / nb niveaux

    # Toiture / combles
    u_ph, n_ph = uph(isole=False, periode=annee)
    parois.append({"nom":"Toiture/combles","type":"toiture","U":u_ph,"S":round(emprise,1),"b":1.0})
    notes.append(n_ph)

    # Plancher bas : méthode Ue si sur terre-plein / vide sanitaire / sous-sol (§3.2.2),
    # sinon Upb direct. Le Ue intègre déjà l'effet tampon du sol (b=1).
    upb0, n_pb = upb(isole=False, periode=annee)
    type_pb = entrees.get("type_plancher_bas", "")
    if entrees.get("pb_sur_lnc") or "terre" in type_pb.lower():
        ue, sp = ue_plancher_bas(upb0, emprise, perim, type_pb)
        parois.append({"nom":"Plancher bas (Ue §3.2.2)","type":"plancher","U":round(ue,3),
                       "S":round(emprise,1),"b":1.0})
        notes.append(f"Plancher bas sur LNC/terre-plein : Ue={ue:.3f} (Upb0={upb0}, 2S/P={sp}) §3.2.2")
    else:
        parois.append({"nom":"Plancher bas","type":"plancher","U":upb0,"S":round(emprise,1),"b":1.0})
        notes.append(n_pb)

    for m in entrees["murs"]:
        notes.append(m.get("note", ""))

    # Menuiseries (baies) — pour GV ET apports solaires
    for bie in entrees["baies"]:
        parois.append({"nom":bie["nom"],"type":"menuiserie","U":bie["U"],"S":bie["S"],"b":bie["b"]})

    # Ponts thermiques détaillés (§3.4) : Σ kψ·l
    mur_isole = any(m.get("isole") for m in entrees["murs"])
    mat = entrees.get("materiau_mur") or "pierre"
    mur_isol = mur_isol_type(mur_isole, mat)
    mur_lourd = mat in ("pierre", "maconnerie_lourde", "beton", "brique_creuse")
    position_men = "tunnel" if mat in ("pierre", "maconnerie_lourde") else "nu_ext"
    lmen_total = sum(4.2 * (p["S"] ** 0.5) for p in parois if p["type"] in ("menuiserie", "porte"))
    pt, pt_detail = calc_ponts_thermiques(
        mur_isol, "non_isole", "non_isole", perim, hsp, nb_niveaux,
        lmen_total, mur_lourd=mur_lourd, position_men=position_men, lp=5)
    notes.append(f"Ponts thermiques §3.4 : {pt:.0f} W/K (mur {mur_isol}, périmètre {perim:.0f} m, "
                 f"{nb_niveaux} niv., lmen {lmen_total:.0f} m)")

    # Renouvellement d'air
    surf_dep_hors_pb = sum(p["b"]*p["S"] for p in parois if p["type"] != "plancher")
    dr, dr_detail = calc_renouv_air(shab, hsp, entrees["ventilation"], surf_dep_hors_pb, annee)

    # Générateur de chauffage
    gen = generateur_force or entrees.get("generateur")
    annee_gen = (gen or {}).get("annee")
    robinet_thermo = entrees.get("robinet_thermo", False)
    emet_reel = entrees.get("emetteur", "radiateur")
    if gen and gen.get("famille", "").startswith("pac"):
        # NB : une PAC est un rétrofit récent — son SCOP dépend de l'année d'installation
        # de la PAC (qualifiants_D18.annee), pas de l'année de construction du bâtiment.
        type_pac = gen["famille"]
        cop = scop_pac(type_pac, emet_reel, zone, annee_gen)
        # §12.1/§12.2/§12.3 — Re, Rd, Rr selon l'émetteur réellement observé
        if "air_air" in type_pac:
            re_, rd_, rr_ = 0.95, 1.0, 0.96            # air soufflé, distribution frigorigène Rd=1
        elif emet_reel == "plancher":
            re_, rd_, rr_ = 1.0, 0.95, 0.95            # plancher chauffant à eau
        else:
            re_, rd_, rr_ = 0.95, 0.91, (0.95 if robinet_thermo else 0.90)  # radiateurs eau
        rend = {"gen":cop, "emission":re_, "distribution":rd_, "regulation":rr_}
        chauffage = {"famille":"pac", "energie":"electricite", "rendements":rend,
                     "label":f"{gen.get('categorie')} (SCOP {cop})", "marque":gen.get("marque")}
    elif gen:
        fam = gen["famille"]
        rend = dict(REND_CHAUFFAGE.get(fam, REND_CHAUFFAGE["chaudiere_gaz"]))
        if fam.startswith("chaudiere") and emet_reel != "plancher":
            rend["regulation"] = 0.95 if robinet_thermo else 0.90
        chauffage = {"famille":fam, "energie":gen["energie"], "rendements":rend,
                     "label":gen.get("categorie"), "marque":gen.get("marque")}
    else:
        chauffage = {"famille":"chaudiere_gaz", "energie":"gaz",
                     "rendements":REND_CHAUFFAGE["chaudiere_gaz"], "label":"chaudière gaz (défaut)"}

    # ECS : lue de l'audit (bloc_8) sinon ballon électrique par défaut (effet joule, Rg=1).
    # Pertes de stockage et Rd calculés conformément (§11.5/§11.6) dans conso_ecs_EF().
    ecs = ecs_force or entrees.get("ecs") or {"famille":"ballon_elec", "energie":"electricite",
                                              "rd":0.87, "categorie":"inconnue", "annee":annee_gen}

    # Intermittence : chauffage central si PAC/chaudière + radiateurs eau ; divisé si élec direct
    type_ch = "divise" if chauffage["famille"] == "electrique" else "central"
    emet = "plancher" if entrees.get("emetteur") == "plancher" else \
           ("convecteur" if type_ch == "divise" else "radiateur")
    inertie = "lourde" if entrees.get("inertie_lourde_ancienne") else "moyenne"

    bat = {
        "shab":shab, "volume":entrees["volume"], "zone":zone, "hsp":hsp,
        "inertie":inertie, "inertie_lourde_ancienne":entrees.get("inertie_lourde_ancienne", False),
        "parois":parois, "baies":entrees["baies"], "ventilation":entrees["ventilation"],
        "ponts_WK":pt, "pt_detail":pt_detail, "altitude_m":altitude_m,
        "perimetre":perim, "nb_niveaux":nb_niveaux, "dr_WK":dr, "dr_detail":dr_detail,
        "chauffage":chauffage, "ecs":ecs,
        "type_chauffage":type_ch, "emetteur":emet, "regulation":"piece", "equip_interm":"absent",
    }
    return bat, notes


# ======================================================================
# 11. CALCUL COMPLET D'UN BÂTIMENT
# ======================================================================
def calculer_batiment(bat, coef_ep_elec=2.3):
    shab = bat["shab"]; zone = bat["zone"]; hsp = bat["hsp"]
    alt = bat.get("altitude_m", 0)
    nadeq, nmax = calc_nadeq(shab)

    dh, nref, esud = sollicitations(zone, bat.get("inertie_lourde_ancienne", False), alt)

    gv, detail_gv = calc_gv(bat["parois"], bat["ponts_WK"], bat["dr_WK"])

    sse = calc_sse_mensuel(bat["baies"], zone)
    besoin_ch, detail_ch = calc_besoin_chauffage(
        gv, shab, nadeq, zone, sse, dh, nref, esud, bat.get("inertie", "moyenne"))

    INT, int_detail = calc_intermittence(
        gv, hsp, shab, bat.get("type_chauffage","central"), bat.get("regulation","piece"),
        bat.get("emetteur","radiateur"), bat.get("equip_interm","absent"), bat.get("inertie","lourde"))

    besoin_ecs, _ = calc_besoin_ecs(nadeq, zone, alt)

    conso_ch = conso_chauffage_EF(besoin_ch, bat["chauffage"]["rendements"], INT)
    conso_ecs, ecs_detail = conso_ecs_EF(besoin_ecs, bat["ecs"], nadeq, zone)
    ecl = conso_eclairage_EF(shab, zone)
    aux = conso_auxiliaires_EF(bat["chauffage"]["famille"], bat["ventilation"])

    conso_vecteurs = {}
    def _add(e, v): conso_vecteurs[e] = conso_vecteurs.get(e, 0.0) + v
    _add(bat["chauffage"]["energie"], conso_ch)
    _add(bat["ecs"]["energie"], conso_ecs)
    _add("electricite", ecl + aux)

    synth = synthese_energetique(conso_vecteurs, shab, coef_ep_elec)
    synth["_detail"] = {
        "GV_WK":round(gv,1), "nadeq":round(nadeq,2), "INT":int_detail,
        "besoin_chauffage_kWh":round(besoin_ch), "besoin_ecs_kWh":round(besoin_ecs),
        "conso_chauffage_EF":round(conso_ch), "conso_ecs_EF":round(conso_ecs), "ecs":ecs_detail,
        "eclairage_EF":round(ecl), "auxiliaires_EF":round(aux),
        "Sse_annuel_moyen":round(sum(sse)/12,2),
        "decomposition_GV":detail_gv, "conso_vecteurs":conso_vecteurs,
        "renouv_air":bat["dr_detail"], "rendement_chauffage":bat["chauffage"]["label"],
    }
    return synth


# ======================================================================
# 12. SCÉNARIOS DE RÉNOVATION (gestes) — recalculés par le moteur
# ======================================================================
GESTES = {
    "ite_murs":      {"cible":"murs","U":0.28,"label":"ITE murs (R≥3,7)"},
    "iti_murs":      {"cible":"murs","U":0.40,"label":"ITI murs (R≥2,7)"},
    "iso_combles":   {"cible":"toiture","U":0.14,"label":"Isolation combles (R≥7)"},
    "iso_rampants":  {"cible":"toiture","U":0.22,"label":"Isolation rampants (R≥4,5)"},
    "iso_plancher":  {"cible":"plancher","U":0.30,"label":"Isolation plancher bas (R≥3)"},
    "menuiseries_dv":{"cible":"menuiserie","U":1.40,"label":"Menuiseries double vitrage FE"},
    "menuiseries_tv":{"cible":"menuiserie","U":0.90,"label":"Menuiseries triple vitrage"},
}
GESTES_SYSTEME = {
    "pac_air_eau":{"famille":"pac","energie":"electricite",
                   "rendements":{"gen":3.2,"emission":0.95,"distribution":0.95,"regulation":0.95},
                   "label":"PAC air/eau performante (SCOP 3,2)"},
    "pac_air_air":{"famille":"pac","energie":"electricite",
                   "rendements":{"gen":3.3,"emission":0.95,"distribution":1.0,"regulation":0.95},
                   "label":"PAC air/air"},
    "chaudiere_gaz_thpe":{"famille":"chaudiere_gaz","energie":"gaz",
                   "rendements":{"gen":0.95,"emission":0.95,"distribution":0.95,"regulation":0.95},
                   "label":"Chaudière gaz THPE"},
    "vmc_df":{"ventilation":"vmc_df","label":"VMC double flux"},
    "vmc_hygro":{"ventilation":"vmc_sf_hygro_b","label":"VMC hygroréglable B"},
    "cet":{"ecs":{"famille":"cet","energie":"electricite","type_cet":"air_exterieur","rd":0.87},
           "label":"Chauffe-eau thermodynamique"},
}


def appliquer_gestes(bat, gestes):
    b = copy.deepcopy(bat)
    labels, postes_isolation = [], set()
    for g in gestes:
        if g in GESTES:
            spec = GESTES[g]
            for p in b["parois"]:
                if p.get("type") == spec["cible"]:
                    p["U"] = min(p["U"], spec["U"])
            if spec["cible"] == "menuiserie":
                for bie in b["baies"]:
                    bie["U"] = min(bie["U"], spec["U"])
            labels.append(spec["label"])
            postes_isolation.add(spec["cible"])
        elif g in GESTES_SYSTEME:
            spec = GESTES_SYSTEME[g]
            if "famille" in spec:
                b["chauffage"] = {"famille":spec["famille"],"energie":spec["energie"],
                                  "rendements":spec["rendements"],"label":spec["label"]}
                b["type_chauffage"] = "divise" if spec["famille"] == "electrique" else "central"
            if "ventilation" in spec:
                b["ventilation"] = spec["ventilation"]
                surf = sum(p["b"]*p["S"] for p in b["parois"] if p["type"] != "plancher")
                b["dr_WK"], b["dr_detail"] = calc_renouv_air(
                    b["shab"], b["hsp"], spec["ventilation"], surf, "")
            if "ecs" in spec:
                b["ecs"] = dict(spec["ecs"])
            labels.append(spec["label"])
    return b, labels, postes_isolation


ORDRE_CLASSES = "GFEDCBA"
def gain_classes(av, ap):
    return ORDRE_CLASSES.index(ap) - ORDRE_CLASSES.index(av)


def verifier_conformite_etape1(synth_initial, synth_etape1, postes_isolation):
    gain = gain_classes(synth_initial["classe_finale"], synth_etape1["classe_finale"])
    nb = len(postes_isolation & {"murs", "toiture", "plancher"})
    return {"gain_classes":gain, "postes_isolation":nb, "conforme":(gain >= 2 and nb >= 2),
            "details":f"Gain {gain} classe(s) (requis ≥2), {nb} poste(s) d'isolation (requis ≥2)"}


def definir_scenarios():
    return {
        "P1_etape2": ["ite_murs","iso_combles","menuiseries_dv","iso_plancher","vmc_hygro"],
        "P1_final":  ["ite_murs","iso_combles","menuiseries_dv","iso_plancher","vmc_df","pac_air_eau","cet"],
        "P2_uneetape":["ite_murs","iso_combles","menuiseries_dv","iso_plancher","vmc_df","pac_air_eau","cet"],
    }


def optimiser_etape1_conforme(bat, initial, coef_ep_elec=2.3):
    candidats = ["ite_murs","iso_combles","menuiseries_dv","iso_plancher","vmc_hygro"]
    gestes = []
    synth = conf = postes = labels = None
    for g in candidats:
        gestes.append(g)
        b2, labels, postes = appliquer_gestes(bat, gestes)
        synth = calculer_batiment(b2, coef_ep_elec)
        conf = verifier_conformite_etape1(initial, synth, postes)
        if conf["conforme"]:
            return gestes, labels, synth, conf, postes
    return gestes, labels, synth, conf, postes


# ======================================================================
# 13. COÛTS & FACTURES (pré-audit indicatif)
# ======================================================================
PRIX = {
    "ite_murs":{"unite":"m2","pu":150,"label":"ITE murs"},
    "iti_murs":{"unite":"m2","pu":70,"label":"ITI murs"},
    "iso_combles":{"unite":"m2","pu":35,"label":"Isolation combles (soufflage)"},
    "iso_rampants":{"unite":"m2","pu":70,"label":"Isolation rampants"},
    "iso_plancher":{"unite":"m2","pu":60,"label":"Isolation plancher bas"},
    "menuiseries_dv":{"unite":"m2","pu":450,"label":"Menuiseries double vitrage FE"},
    "menuiseries_tv":{"unite":"m2","pu":600,"label":"Menuiseries triple vitrage"},
    "pac_air_eau":{"unite":"forfait","pu":13000,"label":"PAC air/eau"},
    "pac_air_air":{"unite":"forfait","pu":9000,"label":"PAC air/air"},
    "chaudiere_gaz_thpe":{"unite":"forfait","pu":6000,"label":"Chaudière gaz condensation THPE"},
    "vmc_df":{"unite":"forfait","pu":5000,"label":"VMC double flux"},
    "vmc_hygro":{"unite":"forfait","pu":2500,"label":"VMC hygroréglable B"},
    "cet":{"unite":"forfait","pu":3000,"label":"Chauffe-eau thermodynamique"},
}
MARGE = 0.25
PRIX_ENERGIE = {"electricite":0.25,"gaz":0.12,"propane":0.16,"fioul":0.13,"bois":0.07,"granules":0.09}


def cout_geste(cle, surfaces):
    if cle not in PRIX:
        return 0, 0, 0, None
    spec = PRIX[cle]
    if spec["unite"] == "m2":
        surf_map = {"ite_murs":"murs","iti_murs":"murs","iso_combles":"toiture",
                    "iso_rampants":"toiture","iso_plancher":"plancher",
                    "menuiseries_dv":"menuiserie","menuiseries_tv":"menuiserie"}
        s = surfaces.get(surf_map.get(cle, ""), 0)
        median = spec["pu"]*s
        detail = f"{spec['label']} : {s:.0f} m² × {spec['pu']} €/m²"
    else:
        median = spec["pu"]; detail = f"{spec['label']} : forfait"
    return round(median), round(median*(1-MARGE)), round(median*(1+MARGE)), detail


def couts_scenario(gestes, surfaces):
    tm = tn = tx = 0; postes = []
    for g in gestes:
        med, mn, mx, det = cout_geste(g, surfaces)
        if det:
            postes.append({"poste":det,"median":med,"min":mn,"max":mx})
            tm += med; tn += mn; tx += mx
    return {"total_median":tm,"total_min":tn,"total_max":tx,"postes":postes}


def facture_annuelle(conso_vecteurs):
    total = 0; detail = {}
    for e, kwh in conso_vecteurs.items():
        cout = kwh * PRIX_ENERGIE.get(e, 0.20)
        detail[e] = round(cout); total += cout
    return round(total), detail


def economies(fi, fa):
    eco = fi - fa
    return round(eco), (round(100*eco/fi, 1) if fi > 0 else 0)


def retour_investissement(cout, eco):
    return round(cout/eco, 1) if eco > 0 else None


LABEL_VERS_CLE = {
    "ITE murs (R≥3,7)":"ite_murs","ITI murs (R≥2,7)":"iti_murs",
    "Isolation combles (R≥7)":"iso_combles","Isolation rampants (R≥4,5)":"iso_rampants",
    "Isolation plancher bas (R≥3)":"iso_plancher","Menuiseries double vitrage FE":"menuiseries_dv",
    "Menuiseries triple vitrage":"menuiseries_tv","PAC air/eau performante (SCOP 3,2)":"pac_air_eau",
    "PAC air/air":"pac_air_air","Chaudière gaz THPE":"chaudiere_gaz_thpe",
    "VMC double flux":"vmc_df","VMC hygroréglable B":"vmc_hygro","Chauffe-eau thermodynamique":"cet",
}
def gestes_labels_vers_cles(labels):
    return [LABEL_VERS_CLE[l] for l in labels if l in LABEL_VERS_CLE]


# ======================================================================
# 14. PIPELINE COMPLET
# ======================================================================
def lancer_pipeline(chemin_json, generateur=None, coef_ep_elec=2.3, altitude_m=0):
    """
    Pipeline 3CL complet.
      coef_ep_elec : coefficient d'énergie primaire de l'électricité
                     (2.3 = 3CL-DPE 2021 ; 1.9 = variante réforme 2026).
      generateur   : override optionnel {"famille":..,"energie":..} (sinon lu de l'audit).
      altitude_m   : altitude du bâtiment (m). ≤400 / 400-800 / >800 sélectionnent la table
                     climatique (§18.2/§18.3). >800 m : repli sur 400-800 m (table sparse).
    """
    entrees, alertes = adapter_json(chemin_json)
    if altitude_m and altitude_m > 800:
        alertes.append(f"Altitude {altitude_m} m > 800 m : table climatique §18.x.3 sparse "
                       "(zones H1a/H2a/H2b non définies) → repli sur la bande 400-800 m.")
    bat, notes = construire_batiment(entrees, generateur_force=generateur, altitude_m=altitude_m)

    surfaces = {}
    for p in bat["parois"]:
        surfaces[p["type"]] = surfaces.get(p["type"], 0.0) + p["S"]

    initial = calculer_batiment(bat, coef_ep_elec)
    facture_init, facture_init_detail = facture_annuelle(initial["_detail"]["conso_vecteurs"])

    # Scénarios
    resultats_scen = {}
    for nom, gestes in definir_scenarios().items():
        b2, labels, postes = appliquer_gestes(bat, gestes)
        synth = calculer_batiment(b2, coef_ep_elec)
        couts = couts_scenario(gestes_labels_vers_cles(labels), surfaces)
        fact_ap, _ = facture_annuelle(synth["_detail"]["conso_vecteurs"])
        eco_eur, eco_pct = economies(facture_init, fact_ap)
        resultats_scen[nom] = {
            "gestes":labels, "postes_isolation":sorted(postes),
            "CEP":synth["CEP"], "EGES":synth["EGES"], "classe_finale":synth["classe_finale"],
            "gain_classes_vs_initial":gain_classes(initial["classe_finale"], synth["classe_finale"]),
            "cout_travaux":couts, "facture_apres_eur":fact_ap,
            "economie_annuelle_eur":eco_eur, "economie_annuelle_pct":eco_pct,
            "retour_investissement_ans":retour_investissement(couts["total_median"], eco_eur),
        }

    # Étape 1 conforme (≥2 classes, ≥2 postes d'isolation)
    g1, l1, s1, conf1, p1 = optimiser_etape1_conforme(bat, initial, coef_ep_elec)
    couts1 = couts_scenario(gestes_labels_vers_cles(l1), surfaces)
    fact1, _ = facture_annuelle(s1["_detail"]["conso_vecteurs"])
    eco1, eco1p = economies(facture_init, fact1)
    resultats_scen["P1_etape1"] = {
        "gestes":l1, "postes_isolation":sorted(p1), "CEP":s1["CEP"], "EGES":s1["EGES"],
        "classe_finale":s1["classe_finale"],
        "gain_classes_vs_initial":gain_classes(initial["classe_finale"], s1["classe_finale"]),
        "cout_travaux":couts1, "facture_apres_eur":fact1,
        "economie_annuelle_eur":eco1, "economie_annuelle_pct":eco1p,
        "retour_investissement_ans":retour_investissement(couts1["total_median"], eco1),
    }

    return {
        "identite":entrees["identite"],
        "parametres":{"coef_ep_elec":coef_ep_elec, "altitude_m":altitude_m,
                      "bande_altitude":("≤400 m" if altitude_m <= 400 else
                                        "400-800 m" if altitude_m <= 800 else ">800 m (repli 400-800)"),
                      "table_climatique":"§18.3 inertie-lourde" if entrees["inertie_lourde_ancienne"]
                                          else "§18.2 standard",
                      "perimetre_m":bat.get("perimetre"), "nb_niveaux":bat.get("nb_niveaux"),
                      "ponts_thermiques":bat.get("pt_detail")},
        "garde_fous":{"notes_enveloppe":notes, "alertes":alertes,
                      "shab_retenue":entrees["shab"], "hsp":entrees["hsp"],
                      "surface_opaque_murs":entrees["surface_opaque_murs"],
                      "surface_ouvertures":entrees["surface_ouvertures"],
                      "ventilation":entrees["ventilation"],
                      "generateur":entrees.get("generateur"),
                      "pieces_exclues":[p[0] for p in entrees["pieces_exclues"]]},
        "etat_initial":{
            "CEP":initial["CEP"], "CEF":initial["CEF"], "EGES":initial["EGES"],
            "classe_energie":initial["classe_energie"], "classe_climat":initial["classe_climat"],
            "classe_finale":initial["classe_finale"],
            "GV_WK":initial["_detail"]["GV_WK"], "INT":initial["_detail"]["INT"],
            "besoin_chauffage_kWh":initial["_detail"]["besoin_chauffage_kWh"],
            "besoin_ecs_kWh":initial["_detail"]["besoin_ecs_kWh"],
            "conso_chauffage_EF":initial["_detail"]["conso_chauffage_EF"],
            "conso_ecs_EF":initial["_detail"]["conso_ecs_EF"],
            "ecs_systeme":initial["_detail"]["ecs"],
            "eclairage_EF":initial["_detail"]["eclairage_EF"],
            "auxiliaires_EF":initial["_detail"]["auxiliaires_EF"],
            "rendement_chauffage":initial["_detail"]["rendement_chauffage"],
            "facture_annuelle_eur":facture_init, "facture_detail_eur":facture_init_detail,
            "decomposition_GV":[{"poste":d["nom"],"WK":d["DP_WK"]}
                                for d in initial["_detail"]["decomposition_GV"]],
            "renouv_air":initial["_detail"]["renouv_air"],
        },
        "scenarios":resultats_scen,
        "conformite_etape1":conf1,
        "note_methodologie":(
            "Calcul 3CL-DPE 2021 (arrêté 31/03/2021, Annexe 1). Conforme sur la structure "
            "GV→besoin→intermittence→conso EP/CO2→étiquette et sur les formules/tables cœur "
            "(F, apports, ECS, Nadeq, INT, éclairage, SCOP PAC §12.4.2, ECS §14, ponts "
            "thermiques §3.4, Ue plancher bas §3.2.2, bandes d'altitude §18.2/§18.3). "
            "Approximations résiduelles documentées : profils de charge des chaudières à "
            "combustion (§13.2, Rg forfaitaire), masques solaires Fe=0,9, Umur_tab des murs "
            "isolés (absent du PDF source), longueurs de ponts thermiques estimées (périmètre), "
            ">800 m replié sur 400-800 m. Coûts/factures = ordres de grandeur (±25%, hors aides)."),
    }


# ═══════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    chemin = sys.argv[1] if len(sys.argv) > 1 else None
    if not chemin:
        print("Usage: python moteur_3cl_complet.py <audit.json> [coef_ep_elec]")
        sys.exit(1)
    coef = float(sys.argv[2]) if len(sys.argv) > 2 else 2.3
    res = lancer_pipeline(chemin, coef_ep_elec=coef)
    print(json.dumps(res, ensure_ascii=False, indent=2))
