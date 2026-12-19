# EventHub

Billetterie locale pour participants, organisateurs et administrateurs. L'application met en œuvre une réservation à quota, un paiement simulé, des billets à code unique et un tableau des ventes construit depuis le journal d'événements.

## Démarrage

Python **3.10 ou supérieur**, aucune dépendance externe pour l'application. Depuis la racine du dépôt :

```bash
python3 -m eventhub.server
```

Depuis le sous-dossier `eventhub/`, la commande `python3 server.py` lance la même application et utilise le dossier de données à la racine du projet.

Ouvrir <http://127.0.0.1:8080>. Le port principal et les cinq suivants doivent être libres. Arrêt avec Ctrl+C. Au redémarrage, les données de `.data/` sont conservées. Pour une seconde démonstration ou une salle de soutenance, utiliser un dossier neuf, par exemple `EVENTHUB_DATA=.soutenance python3 -m eventhub.server`. Voir `.env.example` pour les variables à exporter. Les comptes de démonstration sont publics et leur création peut être désactivée avec `EVENTHUB_SEED=0`.

| Compte | Rôle |
|---|---|
| attendee@demo.test | Participant |
| organizer@demo.test | Organisateur |
| admin@demo.test | Administrateur |

Mot de passe de démonstration pour les trois comptes : `EventhubDemo2026`.

## Démonstration en cinq minutes

1. Participant : réserver Atlas Live, puis choisir **Timeout fournisseur**. Le fournisseur enregistre le paiement avant de retarder la réponse. La saga renouvelle la requête avec la même clé, récupère la décision, puis confirme la commande.
2. Télécharger un billet et copier son code. Dans **Observabilité**, la dernière trace affiche le paiement. La fonction alimente le stockage de billets et la boîte de notifications.
3. Organisateur : afficher **Ventes** pour Atlas Live, puis coller le code dans **Contrôle des billets**. Le second passage renvoie un conflit.
4. Administrateur : ouvrir **Gestion**, puis **Reconstruire la projection**. La projection doit être identique.
5. Organisateur : annuler Atlas Live pour déclencher le remboursement même après check-in. Le participant actualise ses commandes et la boîte de notifications. Pour une annulation individuelle, faire une autre réservation et annuler avant check-in.

Variante reproductible via terminal, sans check-in :

```bash
python3 -m scripts.demo
```

## Tests et contrats

```bash
python3 -m unittest discover -v
```

Les tests système démarrent leur propre instance sur 18080–18085 et utilisent un dossier temporaire. Modifier `EVENTHUB_TEST_PORT` si ces ports sont occupés. Les tests couvrent le rejeu, la dernière place demandée par douze requêtes simultanées, deux issues du paiement, le contrôle d'accès, le check-in et le remboursement forcé.

- OpenAPI : <http://127.0.0.1:8080/openapi.json> et [copie locale](docs/openapi.json).
- [Architecture, contrats, décisions et SLO](docs/architecture.md).
- `/health` sur chaque processus HTTP. `/metrics` et `/trace?id=…` sur la passerelle.
- Cliquez sur le catalogue, les commandes et les ventes pour parcourir l'interface en français.

## Fichiers et environnement

`domain.py` contient les règles pures. `orders.py` et `catalog.py` regroupent leurs cas d'utilisation et reposent sur les adaptateurs de `infra.py`. `gateway.py` expose le contrat public. `payment.py`, `broker.py`, `baas.py` et `functions.py` fournissent les intégrations locales. `server.py` démarre les processus, initialise les bases et lance les abonnés. Les services écoutent uniquement sur loopback. Les fonctions, les trois capacités BaaS, les paiements et la messagerie sont exécutés localement.

Le ZIP livre les fichiers à versionner. Pour créer votre dépôt à partir de cette copie, utilisez `git init`, puis ajoutez et validez les fichiers. Publiez le dépôt sur votre hébergeur de cours si requis.

Le fichier `EventHub.bundle` permet également de récupérer le dépôt avec son commit initial grâce à `git clone EventHub.bundle EventHub`. Pour modifier le rapport, éditer `docs/build_report.py`. Installer ReportLab et Pillow et prévoir les polices DejaVu, puis exécuter `python3 docs/build_report.py Rapport-EventHub.pdf`. Les captures originales sont dans `docs/validation/captures/`.
