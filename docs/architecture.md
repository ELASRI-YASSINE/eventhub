# Architecture et contrats

## Vue d’ensemble

```mermaid
flowchart LR
    U[Interface web] --> G[Passerelle HTTP]
    G --> C[Catalogue]
    G --> A[Identité, objets, livraison]
    G --> O[Commandes]
    O --> C
    C --> CD[(Catalogue)]
    O --> OD[(Événements, outbox, projection)]
    OD --> R[Relais]
    R --> B[Broker durable]
    B --> S[Saga]
    B --> F[Fonction billets et notifications]
    S --> P[Simulateur paiement]
    S --> OD
    F --> A
    A --> AD[(3 bases distinctes)]
    B --> BD[(Journal et curseurs)]
    P --> PD[(Paiements)]
```

## Paiement avec réponse tardive

```mermaid
sequenceDiagram
    actor P as Participant
    participant G as Passerelle
    participant O as Commandes
    participant B as Broker
    participant S as Saga
    participant X as Fournisseur
    participant F as Fonction
    P->>G: Réserver (clé client)
    G->>O: Vérifier quota et inscrire Held
    P->>G: Payer
    G->>O: Inscrire PaymentRequested + outbox
    G-->>P: PAYING
    O-)B: Publier PaymentRequested
    B-)S: Livrer (avec contexte)
    S->>X: Débiter (clé = commande)
    Note over X: Enregistre paid avant de répondre
    S->>X: Timeout, backoff, nouvelle requête
    X-->>S: paid (décision originale)
    S->>O: TicketIssued × N, Confirmed, projection, outbox
    O-)B: Publier Confirmed
    B-)F: Déclencher
    F->>F: Stocker billets, déposer notification
```

Le refus inscrit Released, libère le stock et entraîne une notification. Le timeout de transport laisse PAYING durablement jusqu'à résolution. L'annulation individuelle d'une commande payée exige au moins 24 h avant l'événement et aucun billet utilisé. Le worker repère les annulations et retraits du catalogue, clôture les réservations en attente et demande le remboursement des ventes confirmées. Une commande PAYING reste conservée pendant l'incertitude puis est compensée si son événement a été annulé.

## Contrats événementiels

L'enveloppe porte `id` (identifiant d'idempotence), `order`, `kind`, `v` (version), `at` (epoch secondes), `trace`, `parent` et `data`. Le broker préserve la trace et relie le consommateur au span de sa publication. Le journal de commandes reste la source pour le rejeu. Le broker conserve les messages consommés et un curseur par abonné.

| Événement v1 | Données principales | Publication |
|---|---|---|
| Held | event, title, type, qty, amount, expires, starts, email | Journal |
| PaymentRequested | Held + mode | Saga |
| TicketIssued | code unique | Journal |
| Confirmed | Held + codes | Fonction |
| Released | status, email | Fonction |
| RefundRequested | données Held | Saga |
| Refunded | données Held | Fonction |
| CheckedIn | code | Journal |
| Reminder | données Held | Fonction |

Les valeurs monétaires sont des entiers en centimes de dirham. `domain.upcast` traduit un exemple de contrat historique `Held v0` de `quantity` en `qty`. Une version inconnue est rejetée. Le code de billet combine l'identifiant de commande et un jeton aléatoire. Le contrôle verrouille l'écriture et utilise l'état reconstitué.

## Décisions

- **ADR 1, SQLite par propriétaire.** SQLite WAL est reproductible en salle. `BEGIN IMMEDIATE` garantit l'exclusion des écritures d'inventaire, y compris en concurrence. Le verrou couvre toutes les commandes, ce qui borne le débit. Prévoir PostgreSQL et verrou par événement pour des hôtes distincts.
- **ADR 2, synchroniser seulement les interrogations et commandes courtes.** REST permet au client de recevoir immédiatement un accord ou un refus de stock. Le broker découple le paiement et les effets secondaires, qui ont une durée imprévisible.
- **ADR 3, outbox et idempotence.** Rejouer le relais après un arrêt n'ajoute pas de doublon au broker. L'abonné saga inscrit l'événement traité et les changements métier dans la même transaction. Les écritures chez le fournisseur et les effets de la fonction sont idempotents par clé.
- **ADR 4, reporting.** Reconstruction transactionnelle de la projection à partir de tous les événements, fréquence adaptée à un petit volume. À grande échelle, appliquer les deltas et reconstruire hors ligne depuis un snapshot validé.
- **ADR 5, trois façades BaaS locales.** Identité, stockage d'objets et livraison ont des APIs et bases distinctes derrière un processus commun. En production, prévoir fournisseurs gérés et remplacer ces adaptateurs. Les notifications sont livrées à une boîte interne.
- **ADR 6, FaaS locale.** Le handler reçoit une enveloppe, effectue un travail borné et se termine. Le runtime local réalise l'abonnement et les reprises. Création de billets et notification courtes justifient un déclencheur événementiel.

## SLO et exploitation

| Flux | SLI | SLO de conception |
|---|---|---|
| Réservation | % de réponses techniquement réussies ; latence du span de passerelle p95 | ≥ 99,5 % ; p95 ≤ 300 ms |
| Paiement | % de traitements techniquement réussis ; latence du span de saga p95 | ≥ 99 % ; p95 ≤ 2 s |

`/metrics` utilise le rang supérieur du 95e percentile sur les mesures depuis création de la base de télémétrie. Une indisponibilité technique vaut un échec. Les 400, 401, 403 et 409 sont exclus. Un refus de paiement métier résolu compte comme traitement technique réussi. Le temps de saga inclut le backoff, et la métrique exclut le temps en file. Les tentatives de saga répétées en cas d'indisponibilité sont comptées individuellement. En exploitation, adopter des fenêtres glissantes de 30 jours, un SLI de bout en bout et des compteurs d'âge de file.

Le contexte `X-Trace` / `X-Parent` traverse HTTP et les enveloppes asynchrones. Les traces de réservation et de paiement sont distinctes car elles correspondent à deux actions utilisateur, reliées métier par la commande. La trace de paiement relie la passerelle à la publication, au traitement et à la fonction. L'endpoint de trace local n'expose ni courriels ni payloads. Ses métadonnées restent internes en production.

## Migration depuis un monolithe

1. Installer la passerelle devant le monolithe et typer ses contrats. Migrer identité et notifications via ports, sans changement d'URL client.
2. Extraire le catalogue, importer les données et comparer les lectures hors trafic. Basculer les lectures, puis les écritures éditoriales.
3. Envelopper le paiement dans une interface idempotente. Déléguer l'émission et suivre l'écart entre commandes et paiements.
4. Extraire les commandes par événement. Un seul écrivain par inventaire pendant la migration. Pour l'historique, importer les faits avérés et réconcilier les totaux avant d'activer le nouvel écrivain.
5. Construire le CQRS, comparer les chiffres et basculer l'interface organisateur. Conserver un retour contrôlé tant qu'aucune nouvelle écriture n'existe sur la cible, sinon réimporter les faits avant retour.
