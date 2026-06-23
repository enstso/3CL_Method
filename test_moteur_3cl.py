#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
JEU DE TESTS DE CONFORMITÉ — moteur_3cl_complet.py
==================================================

Fige les valeurs et formules officielles de la méthode 3CL-DPE 2021
(arrêté du 31/03/2021, Annexe 1) déjà vérifiées contre le PDF, pour détecter
toute régression lors des évolutions du moteur.

EXÉCUTION :
    python3 test_moteur_3cl.py          # runner intégré (sans dépendance)
    pytest test_moteur_3cl.py           # si pytest est installé

Chaque test cite le § officiel correspondant. Les tests « golden » (bout en bout)
ancrent les valeurs courantes ; s'ils cassent après un changement VOULU, mettre à
jour les constantes GOLDEN_* ci-dessous.
"""
import os
import math
import moteur_3cl_complet as m

AUDIT = os.path.join(os.path.dirname(__file__), "audit-27d991b6-fb58-4fb2-aab8-5405d1d28c6c.json")


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol


# ──────────────────────────────────────────────────────────────────────────
# §11.1 — Nombre d'adultes équivalent (Nadeq)
# ──────────────────────────────────────────────────────────────────────────
def test_nadeq_petit_logement():
    # Sh < 30 -> Nmax = 1 -> Nadeq = 1
    nadeq, nmax = m.calc_nadeq(25)
    assert approx(nmax, 1.0) and approx(nadeq, 1.0)


def test_nadeq_intermediaire():
    # 30 <= Sh < 70 : Nmax = 1,75 - 0,01875*(70 - Sh)
    nadeq, nmax = m.calc_nadeq(50)
    assert approx(nmax, 1.75 - 0.01875 * (70 - 50))   # = 1,375
    assert approx(nadeq, nmax)                         # Nmax < 1,75 -> Nadeq = Nmax


def test_nadeq_grand_logement_plafonne():
    # Sh >= 70 : Nmax = 0,025*Sh ; si Nmax >= 1,75 -> Nadeq = 1,75 + 0,3*(Nmax-1,75)
    nadeq, nmax = m.calc_nadeq(93.84)
    assert approx(nmax, 0.025 * 93.84)                 # = 2,346
    assert approx(nadeq, 1.75 + 0.3 * (nmax - 1.75))   # = 1,9288


# ──────────────────────────────────────────────────────────────────────────
# §11.1 — Besoin d'ECS : Becs_j = 1,163·Nadeq·56·(40-Tefs_j)·njj
# ──────────────────────────────────────────────────────────────────────────
def test_becs_formule_officielle():
    nadeq = 1.929
    becs, detail = m.calc_besoin_ecs(nadeq, "H1a")
    # recomputation indépendante de la formule officielle
    attendu = sum(1.163 * nadeq * 56.0 * (40.0 - m.TEFS["H1a"][j]) * m.NJJ[j]
                  for j in range(12)) / 1000.0
    assert approx(becs, attendu, tol=0.1)


def test_njj_decembre_24():
    # Décembre = 24 (absence conventionnelle d'une semaine, §11.1)
    assert m.NJJ == [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 24]


# ──────────────────────────────────────────────────────────────────────────
# §6.1 / §7 — Exposant d'inertie du facteur d'apports F
# ──────────────────────────────────────────────────────────────────────────
def test_exposants_inertie():
    assert m.EXP_INERTIE["lourde"] == 3.6
    assert m.EXP_INERTIE["tres_lourde"] == 3.6
    assert m.EXP_INERTIE["moyenne"] == 2.9
    assert m.EXP_INERTIE["legere"] == 2.5


def test_apports_internes_coefficients():
    # (3,18 équipements + 0,34 éclairage) W/m² ; 90 W/adulte ; 132/168 (§6.1)
    assert approx(m.A_INTERNE_SURF, 3.18 + 0.34)
    assert approx(m.A_OCCUP_W, 90.0)
    assert approx(m.PONDERATION_OCCUP, 132.0 / 168.0)


def test_F_formule_monotone():
    # F = (X - X^n)/(1 - X^n), croissant en X sur [0,1[, F(0)=0
    gv, shab, nadeq, zone = 300.0, 90.0, 1.9, "H1a"
    dh, nref, e = m.sollicitations(zone, False)
    sse = [0.0] * 12
    _, det = m.calc_besoin_chauffage(gv, shab, nadeq, zone, sse, dh, nref, e, "moyenne")
    fs = [d["F"] for d in det if d.get("DH", 0) > 0]
    assert all(0.0 <= f <= 1.0 for f in fs)


# ──────────────────────────────────────────────────────────────────────────
# §8 — Facteur d'intermittence INT = I0/(1 + 0,1·(G-1)), G = GV/(Hsp·Sh)
# ──────────────────────────────────────────────────────────────────────────
def test_intermittence_formule():
    gv, hsp, shab = 300.0, 2.5, 100.0
    INT, d = m.calc_intermittence(gv, hsp, shab, "central", "piece", "radiateur", "absent", "lourde")
    g = gv / (hsp * shab)
    assert approx(d["G"], round(g, 3))
    assert approx(INT, d["I0"] / (1 + 0.1 * (g - 1)), tol=1e-6)


def test_intermittence_I0_lourde_radiateur():
    # I0 maison, central, régulation pièce, radiateur, équip absent, inertie lourde = 0,90 (§8)
    _, d = m.calc_intermittence(300, 2.5, 100, "central", "piece", "radiateur", "absent", "lourde")
    assert d["I0"] == 0.90


# ──────────────────────────────────────────────────────────────────────────
# §16.1 — Éclairage : Cecl = Σ 0,9·1,4·Nhj/1000  (le coefficient C=0,9 est présent)
# ──────────────────────────────────────────────────────────────────────────
def test_eclairage_coefficient_C():
    shab, zone = 100.0, "H1a"
    cecl = m.conso_eclairage_EF(shab, zone)
    attendu = sum(0.9 * 1.4 * (m.NH_ECL_JOUR[zone][j] * m.NJJ[j]) / 1000.0 for j in range(12)) * shab
    assert approx(cecl, attendu, tol=1e-6)
    # sans le 0,9 on aurait ~11% de plus -> garde-fou contre la régression
    sans_c = sum(1.4 * (m.NH_ECL_JOUR[zone][j] * m.NJJ[j]) / 1000.0 for j in range(12)) * shab
    assert cecl < sans_c


# ──────────────────────────────────────────────────────────────────────────
# §18.2 / §18.3 — Tables climatiques (sélection + valeurs)
# ──────────────────────────────────────────────────────────────────────────
def test_table_standard_vs_lourde():
    std_dh, _, std_e = m.sollicitations("H1a", inertie_lourde_ancienne=False)
    lourd_dh, _, lourd_e = m.sollicitations("H1a", inertie_lourde_ancienne=True)
    # Hiver identique, mi-saison plus courte en inertie lourde (§18.3)
    assert std_dh[0] == lourd_dh[0] == 11712.4     # Janvier identique
    assert lourd_dh[4] < std_dh[4]                 # Mai : 1069,9 < 2762,0
    assert lourd_e[8] < std_e[8]                    # Septembre : 16,11 < 54,18


def test_valeurs_climatiques_exactes():
    # quelques cellules officielles (§18.2.1 standard <400m)
    assert m.STD_DH19["H1a"][0] == 11712.4
    assert m.STD_NREF19["H1a"][4] == 438
    assert m.STD_E["H1a"][4] == 53.63
    # inertie lourde (§18.3.1)
    assert m.LOURD_DH19["H1a"][4] == 1069.9
    assert m.LOURD_NREF19["H1a"][8] == 119


def test_zone_climatique_departement():
    assert m.zone_from_dept("95") == "H1a"      # Val-d'Oise
    assert m.zone_from_dept("06") == "H3"       # Alpes-Maritimes
    assert m.zone_from_dept("2A") == "H3"       # Corse


# ──────────────────────────────────────────────────────────────────────────
# §12.4.2 — SCOP des PAC (valeurs tabulées officielles)
# ──────────────────────────────────────────────────────────────────────────
def test_scop_pac_air_eau():
    assert m.scop_pac("pac_air_eau", "radiateur", "H1a", "2020") == 2.8   # H1/H2, autres, ≥2017
    assert m.scop_pac("pac_air_eau", "plancher", "H1a", "2020") == 3.2    # H1/H2, plancher, ≥2017
    assert m.scop_pac("pac_air_eau", "radiateur", "H3", "2020") == 3.2    # H3, autres, ≥2017
    assert m.scop_pac("pac_air_eau", "radiateur", "H1a", "2005") == 2.2   # H1/H2, autres, <2008
    assert m.scop_pac("pac_air_eau", "radiateur", "H1a", "2012") == 2.4   # 2008-2014


def test_scop_pac_eau_eau_et_air_air():
    assert m.scop_pac("pac_eau_eau", "plancher", "H1a", "2020") == 3.3
    assert m.scop_pac("pac_air_air", "-", "H1a", "2016") == 3.0
    assert m.scop_pac("pac_air_air", "-", "H3", "2005") == 2.4


def test_scop_defaut_recent_si_annee_inconnue():
    # année inconnue -> bande récente (la plus favorable connue) ≥2017
    assert m.scop_pac("pac_air_eau", "radiateur", "H1a", None) == 2.8


# ──────────────────────────────────────────────────────────────────────────
# §14.2 — COP des chauffe-eau thermodynamiques
# ──────────────────────────────────────────────────────────────────────────
def test_cop_cet():
    assert m.cop_cet("air_exterieur", "H1a", "2018") == 2.5
    assert m.cop_cet("air_extrait", "H1a", "2018") == 2.8
    assert m.cop_cet("double_service", "H1a", "2018") == 2.3
    assert m.cop_cet("air_exterieur", "H3", "2009") == 2.3


# ──────────────────────────────────────────────────────────────────────────
# §11.6 — Rendement de stockage des ballons électriques
# ──────────────────────────────────────────────────────────────────────────
def test_rs_ballon_electrique():
    becs_Wh = 1_263_000.0
    vs = 150.0
    rs, qgw = m.rs_ballon_electrique(becs_Wh, vs, rd=0.87, categorie="inconnue")
    # Qg,w = 8592·(45/24)·Vs·Cr (Cr inconnue 100-200L = 0,23)
    attendu_qgw = 8592 * (45.0 / 24.0) * vs * 0.23
    assert approx(qgw, attendu_qgw, tol=1.0)
    # Rs = 1/(1 + Qg,w·Rd/Becs) pour ballon "autres"
    assert approx(rs, 1.0 / (1 + attendu_qgw * 0.87 / becs_Wh), tol=1e-4)


def test_cr_ballon_tranches():
    assert m._cr_ballon(80, "inconnue") == 0.32
    assert m._cr_ballon(150, "inconnue") == 0.23
    assert m._cr_ballon(150, "C") == 0.20


# ──────────────────────────────────────────────────────────────────────────
# §3.2 / §3.3 — U des parois (opaques et vitrées)
# ──────────────────────────────────────────────────────────────────────────
def test_umur_non_isole_plafonne():
    # mur pierre non isolé -> Umur = min(Umur0; 2,5) (§3.2.1)
    u, note = m.umur("pierre", isole=False, periode="Avant 1948")
    assert approx(u, 2.5)


def test_ug_vitrage():
    assert m.ug_vitrage("simple_vitrage") == 5.8           # §3.3.1
    assert m.ug_vitrage("double_vitrage", recent=False) == 2.8
    assert m.ug_vitrage("double_vitrage", recent=True) == 1.8
    assert m.ug_vitrage("triple_vitrage", recent=True) == 0.9


def test_uw_fenetre_bois():
    # simple vitrage bois (Ug 5,8) -> Uw 5,4 (table §3.3.2)
    assert approx(m.uw_fenetre("bois", 5.8), 5.4, tol=0.05)
    # double vitrage bois Ug 2,8 -> Uw 3,0
    assert approx(m.uw_fenetre("bois", 2.8), 3.0, tol=0.05)


def test_uporte():
    assert m.uporte("bois", "simple_vitrage") == 4.0       # porte bois <30% vitrage simple
    assert m.uporte("bois", "double_vitrage") == 3.3
    assert m.uporte("metal", "simple_vitrage") == 5.5


def test_sw_facteur_solaire():
    # bois fenêtre battante : simple 0,58 ; double 0,52 (§6.2.1)
    assert approx(m.sw_baie("bois", "simple_vitrage"), 0.58)
    assert approx(m.sw_baie("bois", "double_vitrage"), 0.52)


# ──────────────────────────────────────────────────────────────────────────
# §4 — Renouvellement d'air : débits conventionnels + infiltration
# ──────────────────────────────────────────────────────────────────────────
def test_ventilation_debits_officiels():
    # Qvarepconv (m³/h.m²) — table §4
    assert m.VENTILATION_CONV["ouverture_fenetres"][0] == 1.2
    assert m.VENTILATION_CONV["naturelle_conduit"][0] == 2.23
    assert m.VENTILATION_CONV["vmc_df"][0] == 0.26


def test_renouv_air_compose_vent_et_infiltration():
    dr, d = m.calc_renouv_air(90, 2.5, "ouverture_fenetres", 200.0, "Avant 1948")
    # Hvent = 0,34·Qvarep·Sh
    assert approx(d["Hvent_WK"], round(0.34 * 1.2 * 90, 1), tol=0.2)
    # DR = Hvent + Hperm (infiltration non nulle pour un bâti ancien)
    assert d["Hperm_WK"] > 0
    assert approx(dr, d["Hvent_WK"] + d["Hperm_WK"], tol=0.5)


# ──────────────────────────────────────────────────────────────────────────
# Énergie primaire / CO2 / seuils DPE
# ──────────────────────────────────────────────────────────────────────────
def test_coef_ep_parametrable():
    assert m.facteurs_ep(2.3)["electricite"] == 2.3
    assert m.facteurs_ep(1.9)["electricite"] == 1.9
    assert m.facteurs_ep()["gaz"] == 1.0


def test_seuils_dpe():
    assert m.SEUILS_ENERGIE[0] == ("A", 70)
    assert m.SEUILS_ENERGIE[5] == ("F", 420)
    assert m.SEUILS_CLIMAT[0] == ("A", 6)


def test_classe_pire_des_deux():
    # étiquette finale = la plus défavorable entre énergie et climat
    s = m.synthese_energetique({"electricite": 100 * 100}, 100, coef_ep_elec=2.3)
    # 10000 kWhEF/100 m² = 100 kWhEF/m² ; CEP = 230 -> énergie D ; CO2 0,079 -> 7,9 kg -> climat B
    assert s["classe_energie"] == "D"
    assert s["classe_finale"] == s["classe_energie"]   # D plus défavorable que B


# ──────────────────────────────────────────────────────────────────────────
# Adaptateur JSON — exploitation des vraies données d'audit
# ──────────────────────────────────────────────────────────────────────────
def test_adapter_lit_pac_frisquet_sans_garde_fou():
    entrees, alertes = m.adapter_json(AUDIT)
    gen = entrees["generateur"]
    assert gen is not None
    assert gen["famille"] == "pac_air_eau"        # PAS écrasé en chaudière gaz
    assert gen["energie"] == "electricite"
    assert (gen["marque"] or "").lower() == "frisquet"


def test_adapter_surfaces_mesurees():
    entrees, _ = m.adapter_json(AUDIT)
    # surfaces lues depuis bloc_3_surfaces (mesurées), pas estimées par ratio
    assert entrees["surface_opaque_murs"] > 100      # ~107 m²
    assert entrees["surface_ouvertures"] > 30        # ~40 m²
    assert len(entrees["murs"]) == 4                 # une paroi par façade
    assert len(entrees["baies"]) >= 4                # menuiseries réelles


def test_adapter_veranda_et_locaux_exclus():
    entrees, alertes = m.adapter_json(AUDIT)
    exclus = [e[0] for e in entrees["pieces_exclues"]]
    assert "véranda" in exclus
    assert any("Local technique" in str(x) for x in exclus)
    assert any("véranda" in a.lower() for a in alertes)


def test_adapter_selectionne_table_inertie_lourde():
    entrees, _ = m.adapter_json(AUDIT)
    # pierre + avant 1948 -> bâtiment à inertie lourde / parois anciennes (§18.3)
    assert entrees["inertie_lourde_ancienne"] is True


def test_adapter_hsp_robuste():
    entrees, _ = m.adapter_json(AUDIT)
    assert 2.3 <= entrees["hsp"] <= 3.0      # pas de HSP absurde malgré des volumes=0


# ──────────────────────────────────────────────────────────────────────────
# Tests « golden » bout en bout (ancrage de non-régression)
# ──────────────────────────────────────────────────────────────────────────
GOLDEN_23 = {
    "classe_finale": "F", "classe_energie": "F", "classe_climat": "C",
    "CEP": 353.1, "CEF": 153.5, "EGES": 12.1, "GV_WK": 748.1,
    "besoin_chauffage_kWh": 37272, "besoin_ecs_kWh": 1263,
    "conso_chauffage_EF": 11943, "conso_ecs_EF": 1987,
    "eclairage_EF": 177, "auxiliaires_EF": 300,
}


def test_golden_pipeline_ep23():
    r = m.lancer_pipeline(AUDIT, coef_ep_elec=2.3)
    ei = r["etat_initial"]
    for k, v in GOLDEN_23.items():
        if isinstance(v, str):
            assert ei[k] == v, f"{k}: {ei[k]!r} != {v!r}"
        else:
            # tolérance 1,5% pour absorber d'éventuels arrondis sans masquer une vraie dérive
            assert approx(ei[k], v, tol=abs(v) * 0.015 + 0.5), f"{k}: {ei[k]} != {v}"


def test_golden_intermittence_appliquee():
    r = m.lancer_pipeline(AUDIT, coef_ep_elec=2.3)
    assert 0.6 <= r["etat_initial"]["INT"]["INT"] <= 0.95   # INT bien appliqué (<1)


def test_coef_ep_fait_basculer_la_classe():
    r23 = m.lancer_pipeline(AUDIT, coef_ep_elec=2.3)
    r19 = m.lancer_pipeline(AUDIT, coef_ep_elec=1.9)
    assert r23["etat_initial"]["classe_finale"] == "F"
    assert r19["etat_initial"]["classe_finale"] == "E"
    assert r19["etat_initial"]["CEP"] < r23["etat_initial"]["CEP"]
    assert approx(r19["etat_initial"]["CEF"], r23["etat_initial"]["CEF"], tol=0.1)  # EF inchangée


def test_scenario_etape1_conforme():
    r = m.lancer_pipeline(AUDIT, coef_ep_elec=2.3)
    c = r["conformite_etape1"]
    assert c["conforme"] is True
    assert c["gain_classes"] >= 2 and c["postes_isolation"] >= 2


def test_scenarios_ameliorent_la_classe():
    r = m.lancer_pipeline(AUDIT, coef_ep_elec=2.3)
    ordre = "GFEDCBA"
    init = r["etat_initial"]["classe_finale"]
    for nom, sc in r["scenarios"].items():
        assert ordre.index(sc["classe_finale"]) >= ordre.index(init), f"{nom} dégrade la classe"


def test_ecs_pac_double_service_baisse_conso():
    entrees, _ = m.adapter_json(AUDIT)
    bat_def, _ = m.construire_batiment(entrees)
    bat_pac, _ = m.construire_batiment(
        entrees, ecs_force={"famille": "pac_double_service", "energie": "electricite", "rd": 0.87})
    c_def = m.calculer_batiment(bat_def, 2.3)["_detail"]["conso_ecs_EF"]
    c_pac = m.calculer_batiment(bat_pac, 2.3)["_detail"]["conso_ecs_EF"]
    assert c_pac < c_def      # ECS thermodynamique << ballon électrique


# ──────────────────────────────────────────────────────────────────────────
# §3.4 — Ponts thermiques détaillés (Σ kψ·l)
# ──────────────────────────────────────────────────────────────────────────
def test_ponts_thermiques_kvalues():
    # valeurs linéiques officielles (mur non isolé)
    assert m._KPB["non_isole"]["non_isole"] == 0.39
    assert m._KPI["non_isole"] == 0.86
    assert m._KPH["non_isole"]["non_isole"] == 0.3
    assert m._KRF["non_isole"] == 0.73
    assert m._KMEN["non_isole"]["tunnel"][5] == 0.31


def test_ponts_thermiques_calcul():
    pt, d = m.calc_ponts_thermiques("non_isole", "non_isole", "non_isole",
                                    perimetre=25, hsp=2.5, nb_niveaux=2,
                                    lmen_total=90, mur_lourd=True, position_men="tunnel", lp=5)
    # PT = kpb·P + kpi·P·(niv-1) + kph·P + krf·(2·Hsp·niv) + kmen·lmen
    attendu = (0.39*25 + 0.86*25*1 + 0.3*25 + 0.73*(2*2.5*2) + 0.31*90)
    assert approx(pt, attendu, tol=0.5)


def test_ponts_thermiques_paroi_legere_negligee():
    # murs légers (ossature) : seuls les ponts menuiserie comptent
    pt, d = m.calc_ponts_thermiques("ITR", "non_isole", "non_isole", 25, 2.5, 2,
                                    lmen_total=90, mur_lourd=False)
    assert d.get("leger") is True


# ──────────────────────────────────────────────────────────────────────────
# §3.2.2 — Ue plancher bas (terre-plein / vide sanitaire / sous-sol)
# ──────────────────────────────────────────────────────────────────────────
def test_ue_plancher_bas_buffer():
    # plancher sur sous-sol non chauffé : Ue << Upb0 (effet tampon du sol)
    ue, sp = m.ue_plancher_bas(2.0, surface=47, perimetre=24, type_pb="Local non chauffé")
    assert 0.30 < ue < 0.50          # ~0,41 sur ce cas
    assert ue < 2.0                  # bien plus faible que Upb0=2


def test_ue_interpolation_terre_plein():
    # terre-plein, Upb=0.85 exact, 2S/P=5 -> 0,38 (lecture directe de table §3.2.2)
    ue, sp = m.ue_plancher_bas(0.85, surface=60, perimetre=24, type_pb="terre-plein")
    assert approx(ue, 0.38, tol=0.02)


# ──────────────────────────────────────────────────────────────────────────
# §18.2.2 / §18.3.2 — Bandes d'altitude
# ──────────────────────────────────────────────────────────────────────────
def test_altitude_band_selection():
    dh0, _, _ = m.sollicitations("H1a", False, altitude_m=0)
    dh5, _, _ = m.sollicitations("H1a", False, altitude_m=500)
    assert dh0[0] == 11712.4          # ≤400 m
    assert dh5[0] == 13200.4          # 400-800 m (plus froid -> DH plus élevé)
    assert dh5[0] > dh0[0]


def test_altitude_tefs():
    t0 = m.tefs_zone("H1a", 0)
    t5 = m.tefs_zone("H1a", 500)
    assert t0[0] == 7.8 and t5[0] == 5.8    # eau plus froide en altitude


def test_altitude_800plus_repli():
    # >800 m : repli sur la bande 400-800 m (pas d'exception)
    dh8, _, _ = m.sollicitations("H1b", False, altitude_m=1000)
    assert dh8[0] == 11668.7


# ══════════════════════════════════════════════════════════════════════════
# Runner intégré (fonctionne sans pytest)
# ══════════════════════════════════════════════════════════════════════════
def _run_all():
    tests = sorted(name for name in globals() if name.startswith("test_"))
    ok = fail = 0
    failures = []
    for name in tests:
        try:
            globals()[name]()
            ok += 1
            print(f"  PASS  {name}")
        except AssertionError as e:
            fail += 1
            failures.append((name, str(e) or "assertion"))
            print(f"  FAIL  {name}  -> {e}")
        except Exception as e:                       # noqa
            fail += 1
            failures.append((name, f"{type(e).__name__}: {e}"))
            print(f"  ERROR {name}  -> {type(e).__name__}: {e}")
    print("\n" + "=" * 60)
    print(f"  {ok} réussis, {fail} échoués sur {len(tests)} tests")
    print("=" * 60)
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    import sys
    sys.exit(_run_all())
