"""Génère le PDF à partir du texte et des preuves locales (ReportLab)."""
from pathlib import Path
import json
from io import BytesIO
import sys

from PIL import Image as Raster
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT=Path(__file__).resolve().parent
EV=ROOT/"validation"
TARGET=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"Rapport-EventHub.pdf"
font_dir=Path("/usr/share/fonts/truetype/dejavu")
for name,file in (("DV","DejaVuSans.ttf"),("DVB","DejaVuSans-Bold.ttf"),("DVM","DejaVuSansMono.ttf")):
    pdfmetrics.registerFont(TTFont(name,str(font_dir/file)))
pdfmetrics.registerFontFamily("DV",normal="DV",bold="DVB",italic="DV",boldItalic="DVB")
navy=colors.HexColor("#142740")
teal=colors.HexColor("#087568")
muted=colors.HexColor("#536778")
line=colors.HexColor("#D9E5EC")
styles={
    "k":ParagraphStyle("k",fontName="DVB",fontSize=10,leading=14,textColor=teal,spaceAfter=9),
    "cover":ParagraphStyle("cover",fontName="DVB",fontSize=49,leading=55,textColor=navy,spaceAfter=16),
    "deck":ParagraphStyle("deck",fontName="DV",fontSize=16,leading=24,textColor=muted,spaceAfter=22),
    "h":ParagraphStyle("h",fontName="DVB",fontSize=27,leading=34,textColor=navy,spaceAfter=16),
    "s":ParagraphStyle("s",fontName="DVB",fontSize=13,leading=18,textColor=teal,spaceBefore=11,spaceAfter=5),
    "p":ParagraphStyle("p",fontName="DV",fontSize=9.5,leading=14.5,textColor=navy,spaceAfter=8),
    "cap":ParagraphStyle("cap",fontName="DV",fontSize=8,leading=11.6,textColor=muted,spaceBefore=6,spaceAfter=10),
    "cell":ParagraphStyle("cell",fontName="DV",fontSize=8.2,leading=11.4,textColor=navy),
    "th":ParagraphStyle("th",fontName="DVB",fontSize=8.2,leading=11.4,textColor=colors.white),
}
story=[]
W=499


def p(text, style="p"):
    story.append(Paragraph(text,styles[style]))


def page(number,title):
    story.append(PageBreak())
    p(number,"k")
    p(title,"h")


def sub(title, body):
    p(title,"s")
    p(body)


def table(headers, rows, widths):
    data=[[Paragraph(str(cell),styles["th"]) for cell in headers]]
    data.extend([[Paragraph(str(cell),styles["cell"]) for cell in row] for row in rows])
    t=Table(data,colWidths=widths,repeatRows=1,hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),navy),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#EDF5F7"),colors.white]),
        ("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
        ("LINEBELOW",(0,0),(-1,0),1,teal)]))
    story.append(t)
    story.append(Spacer(1,9))


def picture(path, legend, max_height, crop=None):
    with Raster.open(path) as raster:
        w,h=raster.size
        image_source=str(path)
        if crop and crop<h:
            h=crop
            image_source=BytesIO()
            raster.crop((0,0,w,h)).save(image_source,format="PNG")
            image_source.seek(0)
    scale=min(W/w,max_height/h)
    item=Image(image_source,width=w*scale,height=h*scale)
    item.hAlign="CENTER"
    story.append(item)
    p(legend,"cap")


def screen(name,legend,h=300):
    cropping={"01-catalogue":860,"02-billet":590,"04-ventes":780,
              "05-checkin":780,"06-rejeu":840,"07-remboursement":445}
    picture(EV/"captures"/(name+".png"),legend,h,cropping.get(name))


def footer(canvas,doc):
    canvas.setFillColor(teal)
    canvas.rect(47,803,30,4,stroke=0,fill=1)
    canvas.setStrokeColor(line)
    canvas.line(47,44,548,44)
    canvas.setFont("DV",8)
    canvas.setFillColor(muted)
    canvas.drawString(47,30,"EventHub  /  Développement d’applications cloud")
    canvas.drawRightString(548,30,f"{doc.page:02}")


evidence=json.loads((EV/"evidence.json").read_text())
demo=json.loads((EV/"demo-run.json").read_text())
booking=evidence["metrics"]["booking"]
payment=evidence["metrics"]["payment"]
p("PROJET FINAL  /  RAPPORT TECHNIQUE","k")
story.append(Spacer(1,55))
p("EventHub","cover")
p("Billetterie événementielle et traitement distribué des commandes","deck")
p("Application locale reproductible  •  10 décembre 2026","k")
story.append(Spacer(1,20))
p("La dernière place d’un événement doit être attribuée une seule fois, même quand plusieurs personnes réservent simultanément. Un paiement peut être enregistré chez le fournisseur alors que sa réponse se perd. Le système doit alors retrouver la décision, émettre le billet et tenir à jour les ventes.")
p("EventHub répond à ces situations avec une réservation à durée limitée, un journal de commandes rejouable et une saga de paiement. Le rapport documente les invariants, les choix d’architecture et les résultats observés dans les tests et dans Chrome.")
story.append(Spacer(1,20))
table(["Dans ce rapport","Pages"],[
    ("Contexte, usages et qualités","2–3"),("Architecture, saga et implémentation","4–6"),
    ("Validation et captures","7–11"),("Discussion, migration, conclusion et annexes","12–13")
],[426,73])

page("01  /  CONTEXTE ET EXIGENCES","Parcours et périmètre")
p("EventHub met en relation des organisateurs qui publient une offre à capacité fixe et des participants qui cherchent, réservent et paient. L’administrateur modère les publications et les comptes. Le fournisseur de paiement et la livraison constituent des dépendances dont les temps de réponse et la disponibilité peuvent varier.")
p("Les pics d’ouverture des ventes et la reprise après panne motivent la séparation des capacités. Le catalogue doit rester consultable pendant une indisponibilité du fournisseur. Le dossier couvre le code applicatif, les contrats et l’exécution locale.")
table(["ID","Résultat attendu","Implémentation"],[
    ("FR1","Inscription, connexion et profil à trois rôles.","baas.py · gateway.py"),
    ("FR2","Brouillons, types de billets, soumission, publication et annulation.","catalog.py · web.html"),
    ("FR3","Recherche par mot-clé, ville, catégorie et date.","catalog.py · GET /api/events"),
    ("FR4","Réserver jusqu’à 10 unités pendant 10 minutes au plus.","orders.py · Held"),
    ("FR5","Traiter accord, refus et réponse trop tardive.","payment.py · saga"),
    ("FR6","Télécharger un billet muni d’un code contrôlable.","functions.py · objects"),
    ("FR7","Annuler et rembourser selon la politique et le statut de l’événement.","orders.py · RefundPolicy"),
    ("FR8","Consulter confirmations, rappels et annulations.","functions.py · delivery"),
    ("FR9","Lire ventes, revenu et capacité disponible dans une projection.","domain.project · dashboard"),
    ("FR10","Approuver, suspendre, retirer et bloquer.","gateway.py · catalog.py · baas.py"),
    ("FR11","Vérifier un code et refuser son second passage.","orders.py · CheckedIn"),
],[42,280,177])
sub("Règles de gestion","Prix en centimes de dirham. Les quotas deviennent immuables après soumission. La recherche utilise des dates UTC en entrée API et l’interface affiche les horaires de Casablanca. Les notifications apparaissent dans une boîte de démonstration. Les billets sont des fichiers HTML imprimables à code unique.")

page("02  /  QUALITÉS","Cibles mesurables")
table(["Qualité","Critère proposé","Vérification disponible"],[
    ("Cohérence","0 dépassement sur 12 demandes simultanées d’une place. 0 billet sans décision positive dans les scénarios.","Une réservation, onze conflits. Refus sans billet et stock libéré."),
    ("Résilience","Résoudre un retour trop tardif avec un nouvel appel de même clé. Une panne durable laisse la commande récupérable.","Timeout testé, état confirmé. Ouverture du circuit documentée, panne durable non mesurée."),
    ("Scalabilité","Deux points d’entrée appuyés sur le même journal conservent le quota. Identifier les limites du chemin critique.","API sans état de session en mémoire. Essai mono-hôte, montée en charge non mesurée."),
    ("Sécurité","Rejeter toute modération hors rôle et toute session bloquée ; aucun mot de passe dans le stockage ou les logs.","Tests 403 et 401. Empreinte scrypt salée et jetons hachés. Journal exclut les payloads."),
    ("Observabilité","Traces parent-enfant sur HTTP et le broker ; deux indicateurs par flux critique.","Capture et export de trace. Métriques et disponibilité de chaque processus HTTP."),
    ("Maintenabilité","Tester les règles et le rejeu avec Python seul ; exécuter sept tests en une commande.","Trois tests de domaine et quatre tests de système."),
    ("Évolutivité","Remplacer le fournisseur à l’interface de la saga sans modifier le domaine.","La saga reçoit le callable provider ; RefundPolicy encapsule la règle actuelle."),
    ("Portabilité","Démarrer depuis une copie propre avec Python et config d’environnement.","Démarrage local et tests avec ports et répertoires distincts."),
],[85,205,209])
sub("Priorités","Le quota et le lien entre transaction et billets priment sur la vitesse de confirmation. La notification peut être retardée et relancée, car elle ne décide ni du stock ni de l’accès.")
sub("Contraintes de sécurité du prototype","Les processus se limitent à loopback. Les API internes et la télémétrie restent dans ce périmètre. Un déploiement partagé demanderait TLS, contrôle d’accès interservices, durées de conservation des données et limitation des requêtes.")

page("03  /  SOLUTION","Architecture et échanges")
p("La passerelle contrôle les rôles et délègue les cas d’utilisation. Le catalogue possède les métadonnées et les transitions éditoriales. Les commandes possèdent l’inventaire vendu ou réservé, le cycle de commande, le journal des billets et la projection organisateur. Le simulateur possède les décisions de paiement.")
picture(ROOT/"architecture.png","Figure 1. Dépendances applicatives. Les liaisons en pointillés transportent des événements.",250)
table(["Transport","Interactions","Motif"],[
    ("HTTP synchrone","Navigateur → passerelle → identité, catalogue et commandes ; commandes → catalogue.","Les règles d’accès, filtres et décisions de stock doivent répondre dans la requête."),
    ("Broker durable","Outbox → broker → saga et fonction.","Le paiement et les effets secondaires progressent même après la fin de la requête."),
    ("HTTP avec délai","Saga → fournisseur ; fonction → stockage et livraison.","Les clés stables permettent de reprendre une opération à résultat incertain."),
],[101,207,191])
sub("Cloud et services délégués","La configuration externe, les processus sans état utilisateur en mémoire, les APIs réseau et le déclenchement événementiel reproduisent des caractéristiques cloud-native. Les trois capacités BaaS de maquette sont l’identité, les objets et la livraison. Elles ont des bases et des contrats séparés, servis par une façade HTTP commune. La fonction de billets traite une enveloppe, persiste ses effets via ces façades et termine. Les fournisseurs payants ou les runtimes cloud n’ont pas été utilisés.")

page("04  /  COHÉRENCE","Journal, projection et saga")
table(["Étape","Écriture et invariant"],[
    ("Réservation","Le catalogue fournit le type, le prix et la capacité. Une transaction BEGIN IMMEDIATE expire les holds échus, calcule l’occupation à partir du journal et inscrit Held seulement si le quota le permet."),
    ("Paiement","La demande PaymentRequested et son outbox sont atomiques. Le stock reste immobilisé en PAYING. Un paiement rejoué renvoie la première décision du fournisseur grâce à la clé de commande."),
    ("Succès et billets","La saga inscrit les TicketIssued, Confirmed, la projection et l’inbox dans une transaction. Le document téléchargeable est généré ensuite. Son absence temporaire donne une réponse explicite."),
    ("Refus et expiration","Released diminue les réservations. Une expiration en HELD s’applique au prochain passage du worker ou à une nouvelle réservation."),
    ("Remboursement","RefundRequested passe la commande en REFUNDING et invalide l’accès. L’appel idempotent au fournisseur précède Refunded, qui retire les soldes et le revenu de la projection."),
    ("Contrôle","Le code est associé à une commande confirmée et à un événement publié de l’organisateur. L’inscription de CheckedIn et le contrôle d’usage sont sérialisés."),
],[104,395])
sub("Versionnement et CQRS","Le journal conserve les faits ordonnés, leur version et le contexte de trace. Le rejeu reconstruit le statut et l’usage des codes. La projection lit ces mêmes faits pour calculer ventes et réservations par type. Le reliquat est calculé avec les quotas du catalogue. L’upcaster convertit l’ancien champ quantity en qty et refuse les versions inconnues.")
sub("Reprise après interruption","Le relais peut republier après un arrêt entre l’envoi et l’effacement de l’outbox. Le broker déduplique sur l’identifiant du message. Le consommateur saga déduplique dans son inbox. La fonction réutilise le code du billet et l’identifiant du message comme clés de stockage et de livraison.")
sub("Timeout, backoff et circuit","L’adaptateur attend 250 ms par appel et applique des délais de reprise de 80, 160 et 320 ms. Trois échecs ouvrent le circuit deux secondes. L’abonné acquitte après succès. En cas d’incertitude, le paiement reste en file et l’interface conserve l’état PAYING.")

page("05  /  IMPLÉMENTATION","Architecture du code")
p("Python et SQLite réduisent les dépendances à installer en salle. HTTP, JSON et les contrats documentés rendent les services inspectables. Les branches de la saga et le format d’événement sont testables sans interface graphique. Le broker local matérialise la livraison au moins une fois avec un journal et des curseurs.")
table(["Responsabilité hexagonale","Fichiers et limites"],[
    ("Domaine","domain.py contient règles de remboursement, rejeu et projection. Aucune dépendance au framework, au réseau ou au SQL."),
    ("Application","orders.py orchestre réservation, débit, confirmation et remboursement. catalog.py porte les transitions, baas.py les cas d’usage d’identité et d’intégration."),
    ("Ports et adaptateurs","La saga reçoit le port fournisseur comme callable. infra.py fournit l’HTTP et SQLite. Les ports de persistance sont implicites : les cas d’usage utilisent encore les adaptateurs directement."),
    ("Entrée et exécution","gateway.py impose les rôles et expose l’API. server.py fournit le transport entrant et les workers. functions.py implémente le déclencheur."),
],[132,367])
table(["Patron","Problème résolu et ancrage"],[
    ("Strategy","Politique de remboursement isolée dans RefundPolicy."),
    ("State","Transitions centralisées par statut dans orders.route et replay."),
    ("Adapter","PaymentAdapter traduit le débit, les reprises et le circuit derrière le port fournisseur."),
    ("Observer","Le broker livre les faits aux abonnés saga et fonction avec des curseurs indépendants."),
    ("Projection CQRS","domain.project dérive des vues de vente sans exposer le modèle d’écriture."),
],[111,388])
sub("Entrées et accès","La passerelle vérifie les sessions et les rôles, limite la taille des requêtes et valide les identifiants. Le catalogue vérifie la propriété et les bornes des quotas. Les commandes contrôlent la propriété du billet et du compte. Les montants restent entiers durant le rejeu et dans le fournisseur.")

page("06  /  VALIDATION","Tests et indicateurs")
p("La suite automatisée sépare les tests de règles sans I/O et les tests HTTP sur processus réels. Chaque exécution système utilise ses propres bases temporaires. Le parcours web a été exécuté dans Chrome et le scénario terminal a été lancé séparément après la capture.")
table(["Contrôle","Résultat"],[
    ("Tests automatisés","7 réussis sur 7. Sortie complète dans docs/validation/tests.log."),
    ("Concurrence","12 demandes sur 1 place : 1 accord, 11 conflits ; réémission même clé, même commande."),
    ("Échec métier","Paiement décliné, zéro billet et 24 places disponibles après libération."),
    ("Timeout","La première réponse dépasse le délai de 250 ms. La reprise confirme le paiement, le code est téléchargeable."),
    ("Contrôle et annulation","Le deuxième scan est refusé. L’annulation forcée rembourse et retire revenu et vente de la vue."),
    ("Rejeu",f"Projection identique après {evidence['replay']['events']} événements dans le navigateur. Scénario terminal : {demo['replay_events']} événements, remboursement final confirmé."),
],[126,373])
table(["Flux","Taux et p95 observés","SLO de conception"],[
    ("Réservation",f"{booking['technical_success_pct']} % · {booking['p95_ms']} ms · n={booking['samples']}","≥ 99,5 % · ≤ 300 ms"),
    ("Paiement",f"{payment['technical_success_pct']} % · {payment['p95_ms']} ms · n={payment['samples']}","≥ 99 % · ≤ 2 s"),
],[112,198,189])
p("Les chiffres sont ceux de la capture de démonstration. L’échantillon vérifie l’instrumentation et le calcul du percentile par rang supérieur. Une seule observation par flux ne permet pas de conclure à la tenue des SLO.")
sub("Périmètre de calcul","La réservation mesure la durée et le résultat du span passerelle. Le paiement mesure la durée et le résultat du traitement saga, backoff compris et file exclue. Un refus métier résolu est un succès technique. Les statuts 400, 401, 403 et 409 sont exclus du calcul. Les tentatives saga durables sont comptées séparément. Les objectifs d’exploitation nécessitent une fenêtre de mesure et du trafic représentatif.")

page("07  /  PREUVES D’EXÉCUTION","Catalogue et billet")
screen("01-catalogue","Figure 2. Catalogue de démonstration, filtres et choix de quantité.",310)
screen("02-billet","Figure 3. Commande confirmée et téléchargement du billet après reprise du paiement.",292)

page("08  /  PREUVES D’EXÉCUTION","Trace du paiement")
screen("03-trace","Figure 4. Trace et métriques de la démonstration. Les deux appels au fournisseur, le timeout client, les publications, la saga et la fonction sont visibles.",550)
p("La réservation et le paiement sont deux requêtes utilisateur. La saga propage la trace du paiement de la passerelle au broker puis à la fonction. Les colonnes span et parent permettent de suivre les liens causaux. L’export JSON contient les identifiants complets.")

page("09  /  PREUVES D’EXÉCUTION","Ventes et contrôle d’entrée")
screen("04-ventes","Figure 5. La projection affiche une vente, quinze places disponibles et le revenu correspondant.",293)
screen("05-checkin","Figure 6. Le second passage du même billet est refusé.",293)

page("10  /  PREUVES D’EXÉCUTION","Rejeu et remboursement")
screen("06-rejeu","Figure 7. L’administrateur reconstruit la vue à partir du journal et obtient une projection identique.",293)
screen("07-remboursement","Figure 8. La commande passe à Remboursée après annulation de l’événement.",293)

page("11  /  DISCUSSION ET MIGRATION","Compromis et trajectoire")
sub("Cohérence distribuée","Un débit et une émission de billets appartiennent à deux bases. Un arrêt entre les deux laisse donc un débit enregistré avec commande PAYING. Le mécanisme récupère la décision grâce à l’idempotence du fournisseur puis produit les billets. La garantie démontrée est une convergence après rétablissement. Un rapprochement périodique des paiements serait nécessaire en production.")
sub("Dimensionnement et exploitation","Le verrou d’écriture global SQLite simplifie le quota au prix d’un débit borné. Reconstruire toute la projection à chaque changement a un coût linéaire avec le journal. Le worker de sauvegarde des effets et celui de saga n’ont pas de file d’erreurs dédiée ; un premier message durablement invalide peut retarder un abonné. Les journaux du broker et de télémétrie nécessiteraient une rétention.")
sub("Intégrations et sécurité","Le prototype teste les contrats BaaS et FaaS localement. Une intégration gérée réelle permettrait de tester la disponibilité, les droits d’accès et les contraintes de temps d’exécution. Les règles métier restent pures mais les cas d’usage et la persistance ne sont pas entièrement isolés. Un adaptateur de dépôt explicite faciliterait la migration vers PostgreSQL. Les métadonnées de trace et les services internes sont accessibles depuis le même poste.")
sub("Plan Strangler Fig","Placer d’abord la passerelle devant le monolithe pour stabiliser les URLs. Extraire l’identité et les notifications par abstraction, puis le catalogue dont les lectures se comparent facilement. Isoler le paiement sous un contrat idempotent avant la bascule des commandes. Migrer l’inventaire par événement en conservant un seul écrivain, réconcilier l’historique et valider les ventes. Au retour arrière, les faits écrits sur la cible doivent être reportés avant réouverture de l’ancien écrivain.")
sub("Conclusion","EventHub exerce les parcours de vente, contrôle et remboursement et montre les effets d’une réponse perdue dans une application distribuée. La concurrence sur la dernière place et le rejeu ont été vérifiés. Les prolongements prioritaires sont l’isolation stricte des ports de stockage, le rapprochement du paiement, la projection incrémentale et les essais de dégradation prolongée.")

page("ANNEXES","Installation et douze facteurs")
p("<b>Démarrer</b> depuis la racine avec <b>python3 -m eventhub.server</b> et ouvrir http://127.0.0.1:8080. <b>Tester</b> avec <b>python3 -m unittest discover -v</b>. <b>Démontrer</b> avec <b>python3 -m scripts.demo</b> ou le parcours indiqué dans README.md.")
table(["Facteur","Application au projet"],[
    ("I Base de code","Une base de code pour le prototype, services regroupés dans un dépôt."),
    ("II Dépendances","Bibliothèque standard Python, minimum 3.10. ReportLab et Pillow servent uniquement à régénérer le rapport."),
    ("III Configuration","Port, données et seed par environnement. Aucun secret de production commis."),
    ("IV Services externes","SQLite, broker et fournisseurs locaux. Les processus HTTP forment des dépendances attachées."),
    ("V Build, release, run","Sources distribuées et configuration fournie au démarrage. Build applicatif absent."),
    ("VI Processus","Sessions et état métier persistés en dehors de la mémoire des services."),
    ("VII Port binding","Services HTTP liés à des ports loopback distincts."),
    ("VIII Concurrence","Processus par capacité et threads HTTP. L’écriture SQLite reste sérialisée."),
    ("IX Jetabilité","Arrêt des processus et reprise par stockage durable. Pas de drainage HTTP complet."),
    ("X Parité dev/prod","Tests sur le même code. Écarts de fournisseurs et sécurité à anticiper avant production."),
    ("XI Journaux","Événements techniques JSON sur stdout et consultation locale via télémétrie."),
    ("XII Administration","Rejeu par commande administrative. Tests et scénario invoqués à part."),
],[128,371])
p("<b>Références internes.</b> docs/openapi.json décrit les routes et entrées. docs/architecture.md contient le catalogue événementiel, le diagramme de séquence, les ADR et les SLO. docs/validation/ contient les preuves originales et les sorties de test.")
p("<b>Source de cadrage.</b> Final Project Description.pdf, « Cloud Application Development Project », sections 3 à 7.")
SimpleDocTemplate(str(TARGET),pagesize=A4,rightMargin=48,leftMargin=48,topMargin=54,bottomMargin=56,
                  title="EventHub — Rapport de projet",subject="Architecture, application et validation").build(
                      story,onFirstPage=footer,onLaterPages=footer)
