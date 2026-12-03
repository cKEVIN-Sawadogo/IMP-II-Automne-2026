"""Tests de l'interface web de SS-5 (session d'essai et rendu Dash).

Ils exécutent le jumeau complet au plus vite, sans navigateur : ils vérifient
que l'interface reçoit les sorties de chaque sous-système, que l'essai se
pilote (pause, arrêt) sans abîmer le journal, et que chaque page se construit.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from jumeau.ss5_interface import tableau
from jumeau.ss5_interface.session import ARRETE, EN_COURS, PAUSE, TERMINE, Session, scenarios_disponibles

SCENARIOS = Path(__file__).resolve().parent.parent / "scenarios"


def executer(tmp_path, nom, cycles=None):
    session = Session(tmp_path)
    session.lancer(SCENARIOS / nom, vitesse=None, cycles=cycles)
    session._fil.join(timeout=60)
    return session


def test_les_scenarios_du_dossier_sont_proposes():
    fichiers = {s["fichier"] for s in scenarios_disponibles()}
    assert {"derive_lente.json", "nominal.json", "saut_franc.json"} <= fichiers


def test_la_session_enregistre_chaque_sous_systeme_a_chaque_cycle(tmp_path):
    session = executer(tmp_path, "derive_lente.json")
    inst = session.instantane(complet=True)
    assert session.statut == TERMINE
    assert inst["n"] == 2400
    for cle in ("vraie", "mesure", "attendu", "residu", "somme_haut"):
        assert all(len(serie) == 2400 for serie in inst[cle].values()), cle
    assert all(m["cycles"] == 2400 for m in inst["modules"].values())
    # La dérive de T injectée à 1 200 s est présentée, après le calage.
    assert [t["vers"] for t in inst["transitions"]] == ["incertain", "normal", "derive"]
    assert inst["transitions"][-1]["variables"] == ["T"] and inst["transitions"][-1]["k"] > 1200
    assert session.verifier_journal() == (True, None, 2400)


def test_le_saut_franc_est_presente_comme_une_anomalie(tmp_path):
    inst = executer(tmp_path, "saut_franc.json").instantane(complet=True)
    assert inst["etat"][-1] == "anomalie"
    assert inst["ss5"]["demande"]["etat"] == "anomalie"


def test_la_mesure_absente_n_est_jamais_tracee_comme_zero(tmp_path):
    inst = executer(tmp_path, "perte_communication.json", cycles=1300).instantane(complet=True)
    absentes = [i for i, s in enumerate(inst["statut_mesure"]["P"]) if s == "absent"]
    assert absentes and all(inst["mesure"]["P"][i] is None for i in absentes)


def test_pause_puis_arret_laissent_un_journal_integre(tmp_path):
    session = Session(tmp_path)
    session.lancer(SCENARIOS / "nominal.json", vitesse=200.0)
    time.sleep(0.3)
    session.mettre_en_pause()
    assert session.statut == PAUSE
    n = len(session.k)
    time.sleep(0.3)
    assert len(session.k) <= n + 1  # au plus le cycle en cours
    session.reprendre()
    assert session.statut == EN_COURS
    session.arreter(attendre=True)
    assert session.statut == ARRETE
    integre, _, entrees = session.verifier_journal()
    assert integre and entrees == len(session.k) > 0


def test_la_reponse_sans_essai_en_cours_est_refusee(tmp_path):
    assert Session(tmp_path).repondre("confirme") == "Aucun essai en cours."


def test_les_quatre_etats_ont_des_symboles_distincts():
    assert len(set(tableau.SYMBOLES_SVG.values())) == 4
    assert len(set(tableau.FORMES.values())) == 4


@pytest.mark.parametrize("nom", ["derive_lente.json", "perte_communication.json", "hors_plage.json"])
def test_chaque_page_se_construit(tmp_path, nom):
    session = executer(tmp_path, nom)
    app = tableau.creer_application(session)
    assert app.layout is not None
    inst = session.instantane(complet=True)
    sorties = tableau._rendre_conduite(session.instantane(), inst, detail_ouvert=True)
    assert len(sorties) == 21
    modules, classes = tableau._rendre_modules(inst)
    assert len(modules) == len(classes) == 6
    tableau._rendre_journal(inst, None)
    for figure in (tableau.figure_grandeurs, tableau.figure_residus, tableau.figure_sommes,
                   tableau.figure_chronologie):
        assert figure(inst).data


def test_les_pages_se_construisent_avant_le_premier_essai(tmp_path):
    session = Session(tmp_path)
    tableau.creer_application(session)
    inst = session.instantane()
    assert len(tableau._rendre_conduite(inst, inst, detail_ouvert=True)) == 21
    tableau._rendre_modules(inst)
    tableau._rendre_journal(inst, None)


def test_chaque_evenement_est_decrit_en_francais(tmp_path):
    inst = executer(tmp_path, "hors_plage.json").instantane(complet=True)
    categories = {tableau._decrire_evenement(e)[0] for e in inst["evenements"]}
    assert "Autre" not in categories
    assert {"Défaut injecté", "Mesure", "État", "Référence"} <= categories


def test_l_heure_affichee_est_celle_de_l_est_du_canada():
    from datetime import datetime, timezone
    # Le journal est en UTC ; l'affichage est en heure de l'Est (UTC-5 l'hiver, UTC-4 l'été).
    assert tableau._heure("2026-11-20T05:00:00.000+00:00") == "00:00:00"
    assert tableau._heure("2026-07-01T16:00:00.000+00:00") == "12:00:00"
    assert tableau._sigle(datetime(2026, 11, 20, 12, tzinfo=timezone.utc)) == "HNE"
    assert tableau._sigle(datetime(2026, 7, 1, 12, tzinfo=timezone.utc)) == "HAE"


def test_l_axe_du_temps_couvre_tout_le_scenario(tmp_path):
    session = executer(tmp_path, "saut_franc.json", cycles=300)
    inst = session.instantane(complet=True)
    for figure in (tableau.figure_grandeurs, tableau.figure_residus, tableau.figure_sommes):
        assert list(figure(inst).layout.xaxis.range) == [0, 300]


# ----- Correctif G1 : la réponse de l'opérateur passe par la file des confirmations -----
# Décision d'architecture du 19 novembre, point 4 ; EX-F-09.

def _attendre_demande(session, delai=60):
    """Attend que SS-5 ouvre une demande de confirmation (cycle 1 270 sur derive_lente)."""
    limite = time.monotonic() + delai
    while getattr(session._ss5, "demande", None) is None:
        assert session.actif and time.monotonic() < limite, "aucune demande de confirmation"
        time.sleep(0.002)


def _evenements_par_entree(dossier):
    import json
    import sqlite3
    cx = sqlite3.connect(Path(dossier) / "journal.sqlite")
    try:
        lignes = cx.execute("SELECT k, contenu FROM journal ORDER BY sequence").fetchall()
    finally:
        cx.close()
    return [(k, json.loads(contenu)["evenements"]) for k, contenu in lignes]


def test_la_reponse_de_l_operateur_passe_par_la_file_et_sa_reception_est_journalisee(tmp_path):
    from jumeau.ss6_journal import verifier
    session = Session(tmp_path)
    session.lancer(SCENARIOS / "derive_lente.json", vitesse=None)
    _attendre_demande(session)
    session.mettre_en_pause()
    k_demande = session._ss5.demande["k"]
    assert "invalide" in session.repondre("oui").lower()
    message = session.repondre("confirme")
    session.reprendre()
    session._fil.join(timeout=60)
    assert message == "Réponse transmise ; elle sera journalisée au cycle suivant."

    entrees = [(k, [e["type"] for e in evs]) for k, evs in _evenements_par_entree(session.sortie)
               if any(e["type"] == "confirmation_operateur" for e in evs)]
    assert len(entrees) == 1, entrees
    k, types = entrees[0]
    assert k > k_demande
    assert types.index("confirmation_operateur") < types.index("reponse_operateur")
    assert "confirmation_sans_effet" not in types
    rapport = verifier(session.sortie)
    assert rapport.confirmations == 1 and rapport.reponses == 1
    assert rapport.integre


def test_une_reponse_a_une_demande_perimee_est_journalisee_sans_effet(tmp_path):
    session = Session(tmp_path)
    session.lancer(SCENARIOS / "derive_lente.json", vitesse=None)
    _attendre_demande(session)
    session.mettre_en_pause()
    k_demande = session._ss5.demande["k"]
    session._orch.confirmations.deposer({"k_demande": k_demande - 1, "decision": "confirme"})
    session.reprendre()
    session._fil.join(timeout=60)

    sans_effet = [e for _, evs in _evenements_par_entree(session.sortie) for e in evs
                  if e["type"] == "confirmation_sans_effet"]
    assert [e["motif"] for e in sans_effet] == ["demande_perimee"]
    reponses = [e for _, evs in _evenements_par_entree(session.sortie) for e in evs
                if e["type"] == "reponse_operateur"]
    assert reponses == []


def test_l_orchestrateur_voit_la_demande_de_ss5_a_travers_l_enveloppe(tmp_path):
    session = Session(tmp_path)
    session.lancer(SCENARIOS / "derive_lente.json", vitesse=None)
    _attendre_demande(session)
    session.mettre_en_pause()
    try:
        assert session._orch.modules["ss5"].demande == session._ss5.demande
    finally:
        session.arreter(attendre=True)


def test_sans_demande_en_cours_la_reponse_est_refusee(tmp_path):
    session = Session(tmp_path)
    session.lancer(SCENARIOS / "nominal.json", vitesse=200.0)
    time.sleep(0.2)
    try:
        assert session.repondre("confirme") == "Aucune demande de confirmation en cours."
    finally:
        session.arreter(attendre=True)


def test_l_interface_n_appelle_jamais_ss5_directement():
    dossier = Path(__file__).resolve().parent.parent / "jumeau" / "ss5_interface"
    for nom in ("session.py", "tableau.py"):
        assert "_ss5.repondre(" not in (dossier / nom).read_text(encoding="utf-8"), nom


# ----- Correctif G2 : mode opérateur sans grandeurs vraies (essai EX-Q-03) -----

def _page_en_json(app):
    """La page entière, composants imbriqués compris, comme Dash l'envoie au navigateur."""
    import json
    from plotly.utils import PlotlyJSONEncoder
    disposition = app.layout() if callable(app.layout) else app.layout
    return json.loads(json.dumps(disposition, cls=PlotlyJSONEncoder))


def _texte_de_la_page(app) -> str:
    import json
    return json.dumps(_page_en_json(app), ensure_ascii=False)


def _identifiants_de_la_page(app) -> set:
    ids = set()

    def parcourir(noeud):
        if isinstance(noeud, dict):
            if "id" in noeud.get("props", {}):
                ids.add(noeud["props"]["id"])
            for v in noeud.values():
                parcourir(v)
        elif isinstance(noeud, list):
            for v in noeud:
                parcourir(v)
    parcourir(_page_en_json(app))
    return ids


def test_en_mode_operateur_aucune_grandeur_vraie_n_est_enregistree(tmp_path):
    session = Session(tmp_path, mode="operateur")
    session.lancer(SCENARIOS / "derive_lente.json", vitesse=None, cycles=700)
    session._fil.join(timeout=60)
    inst = session.instantane(complet=True)
    assert inst["n"] == 700
    assert all(x is None for serie in inst["vraie"].values() for x in serie)


def test_en_mode_developpement_les_grandeurs_vraies_restent_enregistrees(tmp_path):
    inst = executer(tmp_path, "derive_lente.json", cycles=50).instantane(complet=True)
    assert all(x is not None for serie in inst["vraie"].values() for x in serie)


def test_la_page_operateur_ne_montre_que_la_conduite(tmp_path):
    session = Session(tmp_path, mode="operateur")
    app = tableau.creer_application(session, scenario_initial=str(SCENARIOS / "derive_lente.json"),
                                    mode="operateur")
    texte = _texte_de_la_page(app)
    for interdit in ("vraie", "Analyse", "choix-scenario", "description-scenario", "derive_lente",
                     "Dérive lente", "Chaîne de traitement"):
        assert interdit not in texte, interdit
    for attendu in ("vue-permanente", "bouton-lancer", "bouton-pause", "bouton-arreter", "bouton-confirmer"):
        assert attendu in texte, attendu


def test_la_page_de_developpement_garde_l_analyse(tmp_path):
    texte = _texte_de_la_page(tableau.creer_application(Session(tmp_path)))
    assert "Analyse" in texte and "choix-scenario" in texte


@pytest.mark.parametrize("mode", ["developpement", "operateur"])
def test_chaque_rappel_vise_des_elements_presents_dans_la_page(tmp_path, mode):
    session = Session(tmp_path, mode=mode)
    app = tableau.creer_application(session, scenario_initial=str(SCENARIOS / "derive_lente.json"), mode=mode)
    ids = _identifiants_de_la_page(app)
    for cle, rappel in app.callback_map.items():
        sorties = [s.split(".")[0] for s in cle.strip(".").split("...")]
        entrees = [e["id"] for e in rappel["inputs"] + rappel.get("state", [])]
        manquants = [i for i in sorties + entrees if i not in ids]
        assert not manquants, (cle, manquants)


def test_l_en_tete_operateur_ne_nomme_pas_le_scenario(tmp_path):
    session = Session(tmp_path, mode="operateur")
    app = tableau.creer_application(session, scenario_initial=str(SCENARIOS / "derive_lente.json"),
                                    mode="operateur")
    session.lancer(SCENARIOS / "derive_lente.json", vitesse=None, cycles=100)
    session._fil.join(timeout=60)
    cle = next(c for c in app.callback_map if "entete-essai.children" in c)
    sorties = [{"id": s.split(".")[0], "property": s.split(".")[1]} for s in cle.strip(".").split("...")]
    import json
    reponse = json.dumps(json.loads(app.callback_map[cle]["callback"](1, outputs_list=sorties)),
                         ensure_ascii=False)
    assert "Dérive lente" not in reponse and "Graine" not in reponse
    assert "TERMINÉ" in reponse


def test_lancer_propose_l_option_mode():
    import os
    import subprocess
    import sys
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, "lancer.py", "--help"], cwd=Path(__file__).resolve().parent.parent,
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert "--mode" in p.stdout and "operateur" in p.stdout
