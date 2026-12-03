# Prototype : jumeau numérique de surveillance

Ce dossier contient le logiciel du projet IMP2 (6GEN135). C'est un squelette qui tourne de bout en bout : les six sous-systèmes existent, se parlent selon le contrat de données et écrivent un journal intègre. Plusieurs modules sont encore des versions provisoires, que leurs responsables remplacent un à un sans toucher au reste.

## Lancer le prototype (Windows, PowerShell)

Depuis le dossier `logiciel` :

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Un scénario, avec l'affichage de l'opérateur dans la console
.\.venv\Scripts\python.exe lancer.py scenarios\derive_lente.json

# Le même, au rythme réel, avec l'interface opérateur dans le navigateur (Ctrl+C pour arrêter)
.\.venv\Scripts\python.exe lancer.py scenarios\derive_lente.json --temps-reel

# L'interface seule : le scénario et la cadence se choisissent dans la page
.\.venv\Scripts\python.exe lancer.py --interface

# Temps réel en mode texte, sans navigateur
.\.venv\Scripts\python.exe lancer.py scenarios\derive_lente.json --temps-reel --console

# Vérifier un journal produit : chaîne SHA-256, sceaux et complétude
.\.venv\Scripts\python.exe lancer.py --verifier sorties\<dossier>\journal.sqlite

# Tous les tests
.\.venv\Scripts\python.exe -m pytest
```

Chaque essai écrit dans `sorties\<scénario>_<date>\` :

- `journal.sqlite` : le journal de SS-6, une entrée par cycle, chaînée par SHA-256. La première entrée contient l'en-tête de l'essai : versions de Python et des bibliothèques, commit, graine et empreinte du scénario.
- `sceaux.sqlite` : les sceaux de SS-6, signés (Ed25519) tous les 60 cycles, plus un sceau final à l'arrêt normal. Les clés sont dans `sorties\cles_ss6\` ; elles ne sont jamais poussées sur GitHub.
- `verite.csv` : les grandeurs vraies de SS-1, réservées au banc d'essai pour la validation.
- `resume.json` : les changements d'état et l'état final.

## Interface opérateur (SS-5)

**Essai d'utilisabilité (EX-Q-03).** En mode opérateur, la page ne montre que la conduite : ni grandeurs vraies de SS-1, ni chaîne de traitement, ni analyse, ni journal, ni nom de scénario. L'animateur choisit le scénario en ligne de commande, puis clique sur « Lancer l'essai » (cadence × 60 proposée) :

```powershell
.\.venv\Scripts\python.exe lancer.py scenarios\derive_lente.json --interface --mode operateur
```

L'interface s'ouvre dans le navigateur à l'adresse http://127.0.0.1:8050/ (option `--port` pour en changer, `--sans-navigateur` pour ne pas l'ouvrir automatiquement). Elle lance le jumeau complet et montre les sorties de chaque sous-système, cycle par cycle.

- **Barre d'essai** : choix du scénario, cadence (temps réel, × 10, × 60, au plus vite), mode tolérant aux pannes, lancement, pause et arrêt. Un nouveau scénario ne s'applique qu'au clic sur « Lancer l'essai ».
- **Chaîne de traitement** : toujours visible, une carte par sous-système avec sa sortie du cycle courant, son nombre de cycles et son temps de calcul.
- **Conduite** : état codé par la forme, la couleur et le libellé (cercle normal, triangle hachuré dérive, octogone anomalie, carré pointillé incertain), confiance, heure d'entrée dans l'état, bandeau des trois variables, vue de détail en un clic, demande de confirmation de l'opérateur, chronologie et historique des transitions.
- **Analyse des sous-systèmes** : grandeurs vraies, mesures et valeurs attendues (SS-1 à SS-3), résidus normalisés (SS-3), sommes cumulées et seuil h (SS-4), état et confiance (SS-4, SS-5).
- **Journal** : vérification de la chaîne SHA-256 (SS-6) et événements de l'essai, filtrables par catégorie.
- **Noir et blanc** : bouton de l'en-tête qui montre que les quatre états restent distincts sans couleur.

Les heures sont affichées en heure de l'Est (HNE ou HAE) ; le journal reste horodaté en UTC. Pour une présentation, la cadence × 60 montre la dérive lente en une vingtaine de secondes. L'interface affiche et journalise seulement : elle n'émet aucune commande vers l'installation (EX-F-08).

## Scénarios disponibles

| Fichier | Ce qui est injecté | Ce qui est attendu |
|---|---|---|
| `nominal.json` | Rien, pendant 7 200 cycles (durée D) | État normal après le calage ; fausses alarmes comptées |
| `derive_lente.json` | Dérive de 0,01 σ par cycle sur T à partir de 1 200 s | État « dérive » sur la température |
| `perte_communication.json` | Coupure de P pendant 60 s à partir de 1 200 s | État « incertain » au troisième cycle, puis retour à la normale |
| `hors_plage.json` | Valeur de Q hors étendue pendant 10 s | Valeur rejetée, journalisée, non propagée (EX-Q-04) |
| `saut_franc.json` | Saut de 6 σ sur Q à partir de 1 200 s | État « anomalie » |

Pendant les 600 premiers cycles, l'état est « incertain » : SS-3 se cale sur les mesures et ne peut pas encore conclure.

## Structure

```
logiciel/
  jumeau/
    contrat.py          Contrat de données (tableau 7-2) : Mesure, Statut, Etat, T_CYCLE
    interface.py        Classe SousSysteme : demarrer, etape, arreter
    orchestrateur.py    Boucle à pas fixe et acheminement des données
    etat_partage.py     Cache lu par l'interface et file des confirmations de l'opérateur
    scenario.py         Lecture et contrôle d'un scénario
    ss1_boucle/         Ibrahima    modèle 0D à cinq volumes (repris de son dossier de validation)
    ss2_mesures/        Sidiki      bruit, biais et défauts d'EX-F-02
    ss3_reference/      Raouf       modèle 0D réduit en boucle ouverte, calé sur 600 cycles
    ss4_decision/       Rayane      somme cumulée, seuil instantané, état incertain
    ss5_interface/      Jérémie     affichage texte et interface web Plotly Dash (session.py, tableau.py)
    ss6_journal/        Ibrahima    écrivain (SQLite en mode WAL, chaînage SHA-256), scelleur séparé
                                    (Ed25519) et vérificateur, à partir du prototype de Wilson
  scenarios/            Un fichier JSON par scénario
  tests/                Test de bout en bout et règles d'architecture
  lancer.py             Point d'entrée
```

## Qui reçoit quoi

L'orchestrateur appelle chaque module une fois par cycle avec `etape(k, entrees)` et lui transmet seulement les clés ci-dessous. La docstring en tête de chaque module détaille ses clés d'entrée et de sortie.

| Module | Reçoit | Renvoie |
|---|---|---|
| SS-1 | `consignes` | `grandeurs_vraies` |
| SS-2 | `grandeurs_vraies`, `horodatage_utc` | `mesures` |
| SS-3 | `mesures`, `consignes` | `residus`, `pret`, `attendus` |
| SS-4 | `residus`, `pret` | `etat`, `confiance`, `contributrices`, `sommes` |
| SS-5 | `etat`, `confiance`, `contributrices`, `mesures`, `attendus` | `affichage` |
| SS-6 | `contenu` du cycle, préparé par l'orchestrateur | `sequence`, `empreinte` |

Tout module peut ajouter une clé `evenements` (liste de dict) : l'orchestrateur la verse au journal. Les grandeurs vraies ne vont jamais à SS-3 ni à SS-4 ; un test le vérifie.

## Règles d'intégration

1. **On ne modifie que son dossier.** `contrat.py`, `interface.py` et `orchestrateur.py` ne changent qu'avec l'accord du chargé de projet, parce qu'ils touchent tout le monde.
2. **On garde les mêmes clés d'entrée et de sortie.** L'intérieur du module est libre. Si une clé doit changer, on en parle d'abord.
3. **Une branche par personne, une demande de fusion par changement.** GitHub Actions lance les tests à chaque demande ; une demande dont les tests échouent n'est pas fusionnée.
4. **On ajoute ses propres tests** dans `tests/test_<module>.py`. Ils servent aussi de preuves pour la section « Calculs et tests réalisés » du rapport.
5. **Le réviseur coche la liste de vérification en 6 points**, puis le chargé de projet fusionne.

## Architecture d'exécution (décidée le 19 novembre)

```
                  ┌──────────────── Processus principal ────────────────┐
 Scénario ──────► │ Orchestrateur (T = 1 s) : SS-1 → SS-2 → SS-3 → SS-4 → SS-5 │
                  └─────┬──────────────────────────┬───────────▲─────────┘
               ① écrit le cycle             ② publie         │ ③ prend la réponse
                        ▼                          ▼           │   au cycle suivant
             journal.sqlite (SS-6)         CacheEtat        FileConfirmations
             seule source de vérité        (600 cycles)           ▲
                        │ lecture seule          │ lu chaque seconde │ réponse de l'opérateur
                        ▼                        ▼                   │
             Scelleur (processus séparé,   Interface Plotly Dash ────┘
             seul à lire la clé privée)
```

1. **Une seule source de vérité : le journal de SS-6.** Le cache n'en est qu'une copie partielle.
2. **Le journal d'abord, le cache ensuite.** L'orchestrateur publie un cycle dans le cache seulement après l'avoir écrit au journal : l'opérateur ne voit jamais rien qui ne soit déjà journalisé.
3. **Le cache est jetable.** Il garde les 600 derniers cycles (10 minutes). Quand l'interface redémarre, `CacheEtat.recharger_depuis_journal()` le remplit depuis le journal, sans perte d'historique.
4. **L'interface ne parle jamais aux sous-systèmes.** Elle lit `orchestrateur.cache` et dépose les réponses de l'opérateur avec `orchestrateur.confirmations.deposer(...)`. L'orchestrateur les prend au début du cycle suivant, journalise leur réception (`confirmation_operateur`) et les transmet à SS-5, qui journalise la réponse avec l'instantané de l'écran (`reponse_operateur`, EX-F-09). La demande en cours est publiée dans le cache sous `demande_en_cours` ; la réponse déposée est `{"k_demande": <champ k de la demande>, "decision": "confirme"}` ou `"refuse"`. Une réponse à une demande retirée entre-temps est journalisée sans effet (`confirmation_sans_effet`). Aucune commande ne sort du poste.
5. **Les accès au cache passent par un verrou**, et l'interface reçoit des copies.
6. **Le journal est en mode WAL et validé à chaque cycle.** Le scelleur et l'interface peuvent le lire pendant l'écriture, et un arrêt brutal ne fait perdre que le cycle en cours.
7. **Le scelleur est un processus séparé**, seul à lire la clé privée. SS-6 le lance au démarrage de l'essai (donc avec `lancer.py`, mais aussi dans les tests et la démo). Il lit le journal en lecture seule et pose un sceau tous les 60 cycles, plus un sceau final à l'arrêt normal. `python lancer.py --verifier` contrôle la chaîne, les sceaux et la complétude du journal (une entrée par cycle, changements d'état, confirmations) : un arrêt brutal se voit à l'absence du sceau final.

Ce que l'architecture ne fait pas : redémarrer l'orchestrateur en cours d'essai reprend un **nouvel** essai. L'historique est conservé et l'arrêt brutal est détecté, mais les sommes cumulées et le calage, gardés en mémoire, repartent de zéro.

## Choix techniques retenus

1. **Tout en Python, y compris SS-1 et SS-3.** SS-1 existait déjà en Python, et l'orchestrateur unique est en Python. OpenModelica peut servir à vérifier SS-1 hors ligne, pas à tourner dans la boucle.
2. **SQLite pour le journal**, en mode WAL. Un seul fichier, sans serveur.
3. **T = 1 s.**
4. **SS-5 en Plotly Dash, dans le même processus.** Le jumeau tourne dans un fil d'exécution à part ; la version texte reste disponible pour les essais en mode accéléré.
5. **Versions exactes dans `requirements.txt`.** Toute nouvelle bibliothèque y entre avec sa version exacte (`pip freeze` pour la connaître). Docker est optionnel.

## Premiers constats d'essai

Ces chiffres viennent du squelette, sur 20 graines différentes. Ils sont à reprendre avec les versions finales des modules.

- **Délai de détection de la dérive lente :** environ 75 cycles en médiane, pour 78 prévus par la simulation de la section 8.2 du rapport de concept.
- **Fausses alarmes sur l'essai nominal de 120 minutes :** 13 essais sur 20 en ont produit une. Le rapport prévoyait environ 0,8 fausse alarme par essai avec h = 9. Le repli h = 10 est à examiner (SS-4).
- **Calage de la référence :** avec 120 cycles de calage, le biais résiduel atteignait 0,12 σ, au-dessus de la borne de C1. Le calage est passé à 600 cycles. La démonstration de C1 reste à faire avec le vrai modèle de SS-3.

## Points à confirmer en équipe

- **Flux des consignes vers SS-3.** Confirmé : c'est le flux F7 du rapport 12 (figure 2-1). À faire approuver formellement par l'équipe.
- **Priorité entre une alarme confirmée et l'état incertain** (SS-4).
- **Nombre d'entrées au journal.** Le squelette écrit une entrée par cycle, avec les événements à l'intérieur, pour respecter EX-Q-02. Le tableau 4-5 parlait d'une entrée de plus par événement.
