"""Compréhension des phrases naturelles : reformulation, dates relatives, questions sur un document, comptage."""
import re
from datetime import date

_ESPACES = re.compile(r"\s+")


def nettoyer(texte):
    """« est-il », « y a-t-il », « peux-tu » -> mots séparés ; ponctuation légère retirée (les numéros 2017-342 restent)."""
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", texte)
    t = re.sub(r"[,;:]", " ", t)
    return _ESPACES.sub(" ", t).strip()


# (motif, remplacement) appliqués dans l'ordre sur le texte normalisé (minuscules, sans accents).
_REECRITURES = [
    # politesse et tournures d'introduction
    (r"\b(peux tu|pourrais tu|peux vous|pouvez vous|pourriez vous|je voudrais savoir|je voudrais|j aimerais savoir|"
     r"j aimerais|je souhaite savoir|je souhaite|je veux savoir|je veux|dis moi|donne moi|fais moi voir|"
     r"montre moi|s il te plait|s il vous plait|stp|svp)\b", " "),
    # questions de dénombrement
    (r"\b(combien y a t il|combien y en a t il|quel est le nombre|le nombre|nombre)\b", " combien "),
    # existence et listes
    (r"\b(quels sont|quelles sont|quel sont|y a t il|existe t il|existent ils|je cherche|je recherche|cherche moi)\b", " liste "),
    # portail public
    (r"\b(mis(es)? en ligne|visibles? (sur le )?portail|disponibles? (au|pour le) public|rendus? publics?|sur le portail public)\b", " publies "),
    # textes applicables
    (r"\b(actuellement (en vigueur|applicables?)|qui s appliquent|qui sont applicables|toujours (valables?|applicables?|en vigueur)|"
     r"encore (valables?|applicables?|en vigueur|en application)|en application|non abroge(e|s|es)?|pas abroge(e|s|es)?)\b", " vigueur "),
    # documents non juridiques
    (r"\b(autres documents|documents (internes|administratifs)|hors textes juridiques|pas juridiques?)\b", " non juridiques "),
    # ce qui attend l'utilisateur
    (r"\b(qui m attendent|(qui )?attendent (ma|mon|notre|votre) (validation|verification|action)|a valider|a verifier|"
     r"ce que j ai a faire|mes dossiers|mes taches)\b", " a traiter "),
    # vocabulaire juridique courant
    (r"\b(textes de loi|textes reglementaires|textes officiels|reglementation|legislation)\b", " textes juridiques "),
    # export
    (r"\b(?:mets|mettre|met|sous forme de|au format|en version) (word|pdf|docx)\b", r" exporter \1 "),
    (r"\b(recuperer|sortir|me l envoyer|me les envoyer)\b", " exporter "),
    # avancement
    (r"\b(etat d avancement|ou ca en est|ou est rendu|ou en sont|ou est arrive)\b", " ou en est "),
]
_COMPILEES = [(re.compile(motif), remplacement) for motif, remplacement in _REECRITURES]


def reecrire(texte, aujourdhui=None):
    """Ramène une phrase naturelle à des formes simples (synonymes, dates relatives, politesse)."""
    annee = (aujourdhui or date.today()).year
    t = f" {nettoyer(texte)} "
    for motif, remplacement in _COMPILEES:
        t = motif.sub(remplacement, t)
    t = re.sub(r"\b(cette annee|l annee en cours|annee courante)\b", f" {annee} ", t)
    t = re.sub(r"\b(l annee derniere|l an dernier|l annee passee|annee precedente)\b", f" {annee - 1} ", t)
    t = re.sub(r"\b(?:depuis|sur|durant|pendant) (?:les |ces )?(\d{1,2}) (?:dernieres? )?(?:ans?|annees?)\b",
               lambda m: f" depuis {annee - int(m.group(1))} ", t)
    t = re.sub(r"\bces (\d{1,2}) dernieres annees\b", lambda m: f" depuis {annee - int(m.group(1))} ", t)
    return _ESPACES.sub(" ", t).strip()


_ATTRIBUTS = [
    ("relations", r"\b(qui modifie|qui abroge|quels textes (modifient|abrogent|completent|appliquent)|modifie(e)? par|"
                  r"abroge(e)? par|complete(e)? par|relations?|lie(e)?s? a|quels textes sont lies|textes lies|referencent)\b"),
    ("entree_vigueur", r"\b(entre(e|s)? en vigueur|entree en vigueur|quand entre|a partir de quand|applicable (a partir|depuis))\b"),
    ("date_publication", r"\b(quand a ete publie(e)?|date de publication|publie(e)? quand|date de parution|paru(e)? quand)\b"),
    ("date_texte", r"\b(de quand date|quelle est la date|date du texte|date de signature|date d adoption|"
                   r"quand a ete (signe|pris|adopte|promulgue)(e)?)\b"),
    ("autorite", r"\b(qui a (emis|signe|pris|promulgue|adopte|redige)|quelle autorite|autorite emettrice|emis(e)? par|"
                 r"signe(e)? par|emetteur)\b"),
    ("domaine", r"\b(quel domaine|dans quel domaine|domaine juridique|de quel domaine)\b"),
    ("langue", r"\b(quelle langue|en quelle langue|dans quelle langue)\b"),
    ("source", r"\b(quelle source|provenance|quelle est la source)\b"),
    ("objet", r"\b(de quoi (parle|traite)|quel est l objet|l objet|resume|resumer|que dit|que prevoit|que contient|"
              r"contenu|porte sur|concerne quoi|explique moi|expliquer)\b"),
    ("statut", r"\b(quel est le statut|statut juridique|est ce que .{0,70}(vigueur|abroge|abrogee|applicable|valable)|"
               r"est (il|elle) (en vigueur|abroge|abrogee|applicable|valable|modifie|modifiee)|"
               r"est (il|elle) encore (en vigueur|applicable|valable))\b"),
    ("publication", r"\b(est (il|elle) publie(e)?|est ce que .{0,70}publie(e)?|visible sur le portail|publie sur le portail)\b"),
    ("etape", r"\b(est (il|elle) valide(e)?|quelle etape|a quelle etape)\b"),
    ("type", r"\b(quel type|de quel type|quel est le type)\b"),
    ("numero", r"\b(quel numero|quel est le numero)\b"),
    # formes courtes après une fiche : « et son domaine ? »
    ("domaine", r"\b(son|sa) domaine\b"),
    ("objet", r"\b(son|sa) objet\b"),
    ("autorite", r"\b(son|sa) (autorite|emetteur)\b"),
    ("statut", r"\b(son|sa) statut\b"),
    ("langue", r"\b(son|sa) langue\b"),
    ("source", r"\b(son|sa) source\b"),
    ("etape", r"\b(son|sa) etape\b"),
    ("numero", r"\b(son|sa) numero\b"),
    ("type", r"\b(son|sa) type\b"),
]
_ATTRIBUTS_COMPILES = [(cle, re.compile(motif)) for cle, motif in _ATTRIBUTS]
_INTERROGATIF = re.compile(
    r"\b(est ce que|est il|est elle|sont ils|sont elles|quel|quelle|quels|quelles|qui|quand|de quoi|de quel|"
    r"dans quel|dans quelle|combien)\b"
)

# Mots d'une question sur un document : ils ne font pas partie du sujet recherché.
QUESTION_MOTS = {
    "quoi", "quand", "quel", "quelle", "quels", "quelles", "qui", "est", "sont", "ce", "que", "il", "elle", "ils",
    "elles", "parle", "traite", "dit", "prevoit", "contient", "contenu", "resume", "resumer", "explique",
    "expliquer", "emis", "emise", "signe", "signee", "pris", "prise", "promulgue", "adopte", "redige", "autorite",
    "emettrice", "emetteur", "domaine", "juridique", "langue", "source", "provenance", "objet", "date",
    "publication", "publie", "publiee", "parution", "paru", "entre", "entree", "vigueur", "applicable", "valable",
    "abroge", "abrogee", "abrogent", "modifie", "modifiee", "modifient", "complete", "completent", "appliquent",
    "relations", "relation", "lie", "lies", "referencent", "statut", "visible", "portail", "etape", "valide",
    "validee", "type", "numero", "encore", "signature", "adoption", "partir", "son", "sa", "ses", "porte",
}


def attribut(texte):
    """Information demandée sur un document (« qui a émis… », « de quoi parle… ») ou None."""
    for cle, motif in _ATTRIBUTS_COMPILES:
        if motif.search(texte):
            return cle
    return None


def interrogatif(texte):
    return bool(_INTERROGATIF.search(texte)) or texte.strip().endswith("?")


def limite_n(texte):
    """« les 3 derniers », « le plus récent » : nombre de résultats voulus, ou None."""
    m = re.search(r"\b(\d{1,2}) (?:derniers?|dernieres?|plus recents?|plus recentes?)\b", texte)
    if m:
        return int(m.group(1))
    if re.search(r"\b(?:le|la) (?:dernier|derniere|plus recent|plus recente)\b", texte):
        return 1
    if re.search(r"\b(?:derniers|dernieres|plus recents|plus recentes)\b", texte):
        return 5
    return None


_AFFIRMATIF = re.compile(
    r"^(oui|ok|ouais|d accord|bien sur|volontiers|vas y|allez y|montre les|affiche les|donne les|la liste|"
    r"oui merci|oui s il (te|vous) plait|oui svp|oui stp)[ .!?]*$"
)


def affirmatif(texte):
    return bool(_AFFIRMATIF.match(texte.strip()))


_BAVARDAGE = [
    (r"\b(ca va|comment vas tu|comment allez vous|tu vas bien|vous allez bien)\b", "ca_va"),
    (r"\b(qui es tu|tu es qui|presente toi|tu es quoi|qui etes vous)\b", "identite"),
    (r"\b(que peux tu faire|que sais tu faire|tu peux faire quoi|a quoi sers tu|tu sers a quoi|comment ca marche|"
     r"comment t utiliser|peux tu m aider|tu peux m aider|besoin d aide|aide moi)\b", "aide"),
    (r"\b(au revoir|a bientot|bonne journee|bonne soiree|a plus tard)\b", "adieu"),
]
_BAVARDAGE_COMPILES = [(re.compile(motif), cle) for motif, cle in _BAVARDAGE]


def bavardage(texte):
    """Formules sociales (« ça va ? », « qui es-tu ? ») : renvoie une clé ou None."""
    for motif, cle in _BAVARDAGE_COMPILES:
        if motif.search(texte):
            return cle
    return None


EXEMPLES = [
    "Peux-tu me donner la liste des textes juridiques ?",
    "Quels sont les textes actuellement en vigueur ?",
    "Montre-moi les décrets de 2021",
    "Combien de documents sont publiés ?",
    "Quel est le dernier texte publié ?",
    "Quels documents attendent ma validation ?",
    "De quoi parle le décret 2017-342 ?",
    "Qui a émis la loi portant code des ports ?",
    "Est-ce que le décret 2017-342 est encore en vigueur ?",
    "Quand est entré en vigueur le décret 2021-154 ?",
    "Quels textes modifient le décret sur les redevances ?",
    "Exporte les textes en vigueur en PDF",
    "Peux-tu me télécharger tous les documents publiés en Word ?",
    "Où en est l'arrêté sur la sécurité des quais ?",
    "Comment déposer et publier un document ?",
    "Que dois-je traiter ?",
    "Donne-moi les 3 derniers arrêtés",
    "Les textes juridiques de l'année dernière",
]