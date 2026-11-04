# V07.1 — Temps 1 : Security & Access Control

## 1. Objet

Ce document décrit les changements du premier temps de V07.1 dans le backend `tls-cca-api`.

V07.1 est une phase de stabilisation située après V07 (Vehicles & Inventory) et avant V08. Elle renforce les fondations existantes sans introduire de SaaS/multi-tenant ni réécrire l'architecture.

## 2. Périmètre livré

### 2.1 RBAC et acteurs système

- Les politiques CRM, Vehicles, Sales et Receivables ne doivent plus accorder implicitement des droits sensibles lorsque l'acteur est absent (`actor=None`).
- Les traitements automatisés concernés utilisent un contexte/acteur système explicite et contrôlé.
- Les privilèges d'un utilisateur authentifié sont distingués des privilèges nécessaires à une opération système.
- Les permissions de consultation globale et de modification globale sont séparées. Une permission de lecture globale ne donne pas automatiquement un droit d'écriture global.

### 2.2 Django Admin

Les interfaces Admin des modèles métier sensibles sont restreintes afin d'éviter que des modifications directes contournent les services et invariants métier. Les opérations de gestion doivent passer par les chemins métier autorisés.

### 2.3 Confidentialité des données financières

- Les querysets et endpoints concernés sont limités au périmètre de portefeuille autorisé.
- Les données financières sensibles, notamment le coût d'acquisition d'un véhicule, sont protégées par des permissions dédiées.
- Les autorisations de lecture et d'écriture sont contrôlées séparément.
- Les tests couvrent les accès autorisés et refusés ainsi que les risques de divulgation.

### 2.4 Configuration de production

La configuration de production exige un profil explicite, une base de données PostgreSQL correctement configurée, des secrets valides et les paramètres de sécurité requis. Les configurations dangereuses ou incomplètes doivent empêcher le démarrage plutôt que basculer silencieusement vers une configuration de développement.

## 3. Fichiers et changements

Les modifications du Temps 1 touchent les composants suivants, selon les fichiers effectivement modifiés dans le dépôt :

- `core/security/` : identité/contexte d'exécution système ;
- `crm/`, `vehicles/`, `sales/`, `receivables/` : politiques, périmètres d'accès, serializers, services et tests ;
- `rbac/` et registres de permissions : déclarations et synchronisation des permissions ;
- `*/admin.py` : restrictions des opérations d'administration directe ;
- `config/settings/` et `.env.example` : validation et durcissement de la configuration ;
- tests de sécurité, d'accès et de non-régression.

Le correctif final de régression sur `acquisition_cost` ajuste le test de serializer afin d'isoler la permission du champ des autres champs obligatoires du véhicule. Il ne modifie ni le modèle métier ni les permissions.

## 4. Migrations et dépendances

- Migration créée par le Temps 1 : aucune.
- Dépendance Poetry ajoutée : aucune.

Vérifier néanmoins l'état réel du dépôt avant de valider le commit :

```powershell
poetry run python manage.py makemigrations --check --dry-run
```

## 5. Installation et synchronisation RBAC

Après avoir intégré les fichiers du Temps 1 et ses correctifs dans le dépôt :

```powershell
poetry run python manage.py check
poetry run python manage.py sync_rbac --dry-run
```

Examiner le résultat du mode simulation avant toute synchronisation réelle. Si le résultat est conforme au registre attendu :

```powershell
poetry run python manage.py sync_rbac
```

Ne pas utiliser d'option de suppression/pruning non explicitement prévue pour cette opération.

## 6. Validation

Tests ciblés :

```powershell
poetry run pytest -q crm/tests/test_customer_profile.py crm/tests/test_domain_policies.py vehicles/tests/test_reservations.py vehicles/tests/test_audit_events.py vehicles/tests/test_serializer_security.py notifications/tests/test_vehicle_notifications.py
```

Suite complète :

```powershell
poetry run pytest -q
```

Autres contrôles :

```powershell
poetry run python manage.py check
poetry run python manage.py makemigrations --check --dry-run
poetry run python manage.py spectacular --file openapi-v071-temps1.yaml --validate
```

Le résultat final des tests doit être enregistré avec le commit. Les tests exécutés sur SQLite ne remplacent pas les tests PostgreSQL de concurrence prévus au Temps 2.

## 7. Consignes Git — sauvegarder l'ensemble des changements

Avant le commit :

```powershell
git status --short
git diff --stat
```

Après avoir vérifié que les changements présents correspondent bien au périmètre que tu souhaites enregistrer :

```powershell
git add -A
git diff --cached --check
git diff --cached --stat
```

Relire la liste des fichiers staged avant de committer. `git add -A` inclut aussi les fichiers non suivis ; ne l'utiliser que si tous les changements présents doivent être inclus dans ce commit.

Message recommandé :

```text
security: harden RBAC, admin and financial data access (V07.1 T1)
```

## 8. Limites et suite

Le Temps 1 couvre les contrôles d'accès, les acteurs système, l'Admin, la confidentialité des données financières et la configuration de production.

Il ne clôt pas V07.1. Les sujets suivants restent prévus :

- Temps 2 — Financial & Data Integrity : transactions financières, prévention des surpaiements, concurrence PostgreSQL, inventaires et cohérence du stock.
- Temps 3 — Platform Reliability : stockage documentaire, Transactional Outbox, reprise des notifications et fiabilité de l'audit.
- Validation générale : tests d'intégration, migrations, OpenAPI et non-régression globale.

Aucune architecture SaaS/multi-tenant n'est introduite dans cette étape.
