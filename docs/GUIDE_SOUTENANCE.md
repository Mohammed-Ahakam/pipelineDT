# Guide de soutenance — ShopPulse DataOps (FR)

Document compagnon du `README.md` et de `SECURITY_HANDOFF.md`, destiné à la présentation du
projet devant le jury et à l'organisation du binôme.

---

## 1. Pitch en 30 secondes

« ShopPulse est une plateforme DataOps e-commerce de bout en bout : génération de données
multi-sources, ingestion Bronze, nettoyage Silver avec mise en quarantaine, contrôle qualité
bloquant, entrepôt en étoile Gold et tableaux de bord interactifs. Le pipeline est automatisé,
testé et conteneurisé. Nous le livrons volontairement **non durci** à l'équipe cybersécurité,
avec un dossier d'audit complet : c'est la seconde moitié du projet. »

## 2. Objectifs couverts

| Exigence du sujet | Réalisation |
|---|---|
| Collecter | Générateur multi-sources + endpoint d'ingestion + zone d'atterrissage |
| Nettoyer | Règles Silver, déduplication, intégrité référentielle, quarantaine |
| Analyser | Schéma en étoile + vues KPI + API analytique |
| Tableaux de bord interactifs | Interface de supervision integree, sans CDN (parcours des donnees, KPI, operations, journal) |
| Automatisation | CLI `watch`, scheduler Docker, CI GitHub Actions |
| DataOps | Lineage, idempotence, quality gate, tests, conteneurs |
| Travail pour la cybersécurité | Vulnérabilités documentées + backlog priorisé |

## 3. Architecture en une diapositive

```
incoming → BRONZE (lineage) → SILVER (nettoyage + quarantaine)
        → QUALITY GATE (score ≥ 80, quarantaine ≤ 35 %)
        → GOLD (étoile SQLite + vues KPI) → FastAPI + Dashboard
```

Points à souligner :

- **Séparation des couches** : chaque étape est un module indépendant et testable.
- **Traçabilité** : `_source_file`, `_ingested_at`, `_row_hash` sur chaque enregistrement.
- **Idempotence** : relancer le pipeline ne duplique pas les faits (clés primaires + rebuild).
- **Qualité mesurée** : taux de quarantaine par domaine, score global, arrêt automatique.
- **Automatisation** : watcher, stack Docker à deux services, CI.

## 4. Démonstration pas à pas (10 minutes)

```bash
# 1. Propreté
python -m src.orchestration.cli clean

# 2. Génération (montrer les anomalies injectées ~8 %)
python -m src.orchestration.cli generate --orders 600 --events 1800
head data/incoming/orders_*.csv          # ou ouvrir le CSV

# 3. Pipeline complet
python -m src.orchestration.cli run
#   → montrer le tableau de qualité et le score (~97 %)
#   → montrer data/silver/quarantine et la colonne rejection_reason

# 4. Entrepôt
python -c "import sqlite3; c=sqlite3.connect('data/gold/ecommerce_dw.db'); \
print(c.execute('SELECT * FROM v_kpi_category_sales').fetchall())"

# 5. Dashboard
python -m src.orchestration.cli serve
#   → http://localhost:8000 : KPI, courbe, donut, funnel, audit qualité

# 6. Tests
python -m unittest discover -s tests -v   # 24 tests
```

Optionnel : `docker compose up --build -d` pour montrer l'automatisation 24/7 (API +
scheduler), puis `docker compose down`.

## 5. Défense des choix techniques

| Question probable | Réponse courte |
|---|---|
| Pourquoi pas Airflow/Dagster ? | Livrable autonome, sans infrastructure lourde. Le watcher et le scheduler Docker remplacent le besoin pédagogique ; extension documentée. |
| Pourquoi SQLite ? | Portable, inspectable, suffisant pour le volume de démonstration. Limite mono-écrivain assumée et documentée. |
| Pourquoi des CSV et pas du Parquet ? | Zéro dépendance native, exécution garantie sur toutes les machines. La couche est remplaçable sans changer les contrats. |
| Pourquoi mettre en quarantaine des commandes valides dont le client est invalide ? | L'intégrité référentielle du schéma en étoile prime ; la commande serait orpheline. Le compromis métier est expliqué dans le README. |
| Comment est calculé le score qualité ? | `100 − taux de quarantaine global`, avec un seuil par domaine à 35 % et un seuil global à 80. Un dataset vide échoue volontairement le gate. |
| Pourquoi des failles de sécurité ? | Exigence du handoff : le projet doit être sécurisé par l'équipe cybersécurité. Chaque faiblesse est référencée SEC-xx avec critères d'acceptation. |
| Comment garantissez-vous l'idempotence ? | Rebuild Gold depuis les snapshots Silver + clés primaires + `INSERT OR IGNORE` côté événements. Test `test_06`. |

## 6. Handoff cybersécurité (5 minutes)

1. Ouvrir `SECURITY_HANDOFF.md` : montrer la synthèse, le tableau STRIDE, 2–3 findings.
2. Expliquer la posture : « deny by default » non appliqué, secret statique, PII en clair,
   conteneur root, CI sans scan.
3. Montrer le plan en 5 phases et les critères d'acceptation.
4. Insister sur la règle : **ne pas casser le pipeline**, les tests doivent rester verts.
5. Livrables attendus : registre de findings mis à jour, correctifs, tests sécurité, CI durcie,
   rapport avant/après.

## 7. Répartition suggérée du binôme

| Axe | Responsable | Livrables |
|---|---|---|
| Ingestion + Bronze/Silver | Étudiant A | Générateur, règles, quarantaine, tests |
| Gold + API + dashboard | Étudiant B | Étoile, vues, endpoints, UI |
| Automatisation + CI | Ensemble | CLI, Docker, workflow, smoke test |
| Documentation + handoff | Ensemble | README, guide FR, SECURITY_HANDOFF |

## 8. Limites assumées et pistes d'amélioration

- Ingestion complète à chaque run (pas de watermark incrémental).
- Pas de SCD Type 2 pour les clients.
- Ordonnanceur en processus avec retry, timeout, checkpoint/reprise et backfill par dates (voir README section 14) ; pas de planificateur DAG distribue.
- SQLite mono-écrivain ; pas de Parquet/DuckDB.
- Observabilité limitée (pas de métriques Prometheus ni journaux d'audit).
- Sécurité volontairement incomplète — c'est le périmètre du second groupe.

## 9. Checklist avant remise

- [ ] `python -m unittest discover -s tests -v` → 24 tests OK.
- [ ] `python -m src.orchestration.cli clean` puis `generate` + `run` → gate PASSED.
- [ ] Dashboard accessible et 4 visualisations remplies.
- [ ] `ruff check src config tests` → aucun problème.
- [ ] `docker compose config` valide (et build/up si Docker Desktop démarré).
- [ ] Aucun `.env` réel ni secret personnel dans le dossier.
- [ ] `README.md`, `SECURITY_HANDOFF.md`, `docs/GUIDE_SOUTENANCE.md` à jour.
- [ ] Archivage ZIP sans `__pycache__`, `.venv`, `data_test`.
