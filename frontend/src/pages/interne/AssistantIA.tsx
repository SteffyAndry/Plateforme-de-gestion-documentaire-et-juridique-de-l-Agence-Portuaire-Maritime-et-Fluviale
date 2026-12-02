import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { useSearchParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { createConversation, deleteConversation, envoyerAvis, getConversation, getConversations, sendMessage } from "../../apiIA";
import type { Conversation, Message } from "../../apiIA";
import "./AssistantIA.css";

const SUGGESTIONS = [
    { libelle: "Textes juridiques", question: "Liste des textes juridiques" },
    { libelle: "Textes en vigueur", question: "Textes en vigueur" },
    { libelle: "Documents publiés", question: "Documents publiés" },
    { libelle: "Non juridiques", question: "Documents non juridiques" },
    { libelle: "Catégories", question: "Catégories" },
    { libelle: "À traiter", question: "Que dois-je traiter ?" },
    { libelle: "Guide de dépôt", question: "Comment déposer et publier un document ?" },
];

/** envoyer = true : la question part directement ; sinon elle est placée dans la zone de saisie à compléter. */
const GROUPES = [
    {
        titre: "📚 Consulter, comme dans une conversation",
        exemples: [
            { texte: "Peux-tu me donner la liste des textes juridiques ?", envoyer: true },
            { texte: "Quels sont les textes actuellement en vigueur ?", envoyer: true },
            { texte: "Montre-moi les décrets de 2021", envoyer: true },
            { texte: "Combien de documents sont publiés ?", envoyer: true },
            { texte: "Quel est le dernier texte publié ?", envoyer: true },
            { texte: "Quels documents attendent ma validation ?", envoyer: true },
        ],
    },
    {
        titre: "❓ Poser une question sur un document",
        exemples: [
            { texte: "De quoi parle le décret ", envoyer: false, affichage: "De quoi parle le décret … ?" },
            { texte: "Qui a émis la loi ", envoyer: false, affichage: "Qui a émis la loi … ?" },
            { texte: "Quel est le statut du texte ", envoyer: false, affichage: "Quel est le statut du texte … ?" },
            { texte: "Quand est entré en vigueur le décret ", envoyer: false, affichage: "Quand est entré en vigueur le décret … ?" },
            { texte: "Quels textes modifient le décret ", envoyer: false, affichage: "Quels textes modifient le décret … ?" },
        ],
    },
    {
        titre: "📄 Exporter en Word ou PDF",
        exemples: [
            { texte: "Exporte les textes en vigueur en PDF", envoyer: true },
            { texte: "Peux-tu me télécharger tous les documents publiés en Word ?", envoyer: true },
            { texte: "Exporte les documents en validation en PDF", envoyer: true },
            { texte: "Exporte le texte ", envoyer: false, affichage: "Exporte le texte … en Word" },
        ],
    },
    {
        titre: "💬 Suite de la conversation (après une réponse)",
        exemples: [
            { texte: "Voir plus", envoyer: false },
            { texte: "Et les non juridiques ?", envoyer: false },
            { texte: "Le deuxième", envoyer: false },
            { texte: "Exporte le 2 en PDF", envoyer: false },
            { texte: "Oui", envoyer: false },
        ],
    },
    {
        titre: "🧭 Circuit de validation",
        exemples: [
            { texte: "Comment déposer et publier un document ?", envoyer: true },
            { texte: "Que dois-je traiter ?", envoyer: true },
            { texte: "Quel est le circuit d'un document non juridique ?", envoyer: true },
            { texte: "Où en est le document ", envoyer: false, affichage: "Où en est le document … ?" },
        ],
    },
];

const MARKDOWN = {
    a: ({ node, href, children, ...props }: any) =>
        typeof href === "string" && href.startsWith("/api/") ? (
            <a className="ia-telecharger" href={href} {...props}>
                <span aria-hidden="true">⬇</span> {children as ReactNode}
            </a>
        ) : (
            <a href={href} target="_blank" rel="noreferrer" {...props}>
                {children as ReactNode}
            </a>
        ),
    table: ({ node, ...props }: any) => (
        <div className="ia-table">
            <table {...props} />
        </div>
    ),
};

/** Durée minimale d'affichage de la « réflexion » (en millisecondes). Mettre 0 pour la désactiver. */
const REFLEXION_MIN_MS = 1400;

type MessageUI = Message & { anime?: boolean };

/** Étapes affichées pendant la réflexion : indicatives, choisies selon le type de demande. */
function etapesPour(question: string): string[] {
    const q = question.toLowerCase();
    if (/export|word|pdf|télécharg|telecharg/.test(q)) {
        return ["Analyse de votre demande", "Sélection des documents à exporter", "Préparation des fichiers Word et PDF"];
    }
    if (/circuit|où en est|ou en est|déposer|deposer|publier|valider|traiter|étape|etape/.test(q)) {
        return ["Analyse de votre demande", "Lecture du circuit de validation", "Préparation de vos prochaines étapes"];
    }
    return ["Analyse de votre demande", "Recherche dans les documents autorisés", "Mise en forme de la réponse"];
}

/** Indicateur animé « Réflexion en cours » avec les étapes qui s'enchaînent. */
function Reflexion({ question }: { question: string | null }) {
    const etapes = question ? etapesPour(question) : ["Chargement de la conversation"];
    const [courante, setCourante] = useState(0);

    useEffect(() => {
        setCourante(0);
        if (etapes.length < 2) return;
        const minuterie = window.setInterval(() => setCourante((n) => Math.min(n + 1, etapes.length - 1)), 650);
        return () => window.clearInterval(minuterie);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [question]);

    return (
        <div className="ia-msg" role="status" aria-live="polite">
            <span className="ia-logo ia-logo-pense" aria-hidden="true">
                JD
            </span>
            <div className="ia-reflexion">
                <div className="ia-reflexion-titre">
                    <span className="ia-brillance">Réflexion en cours</span>
                    <span className="ia-points" aria-hidden="true">
                        <i />
                        <i />
                        <i />
                    </span>
                </div>
                <ul className="ia-etapes">
                    {etapes.slice(0, courante + 1).map((etape, k) => (
                        <li key={etape} className={k < courante ? "fait" : "encours"}>
                            {k < courante ? "✓" : "•"} {etape}
                        </li>
                    ))}
                </ul>
            </div>
        </div>
    );
}

/** Affiche la réponse bloc par bloc (effet « l'assistant écrit »), sans casser les tableaux ni les listes. */
function ReponseMarkdown({ contenu, anime, onProgres }: { contenu: string; anime: boolean; onProgres: () => void }) {
    const blocs = useMemo(() => contenu.split(/\n{2,}/), [contenu]);
    const reduit = typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const animer = anime && !reduit && blocs.length > 1;
    const [visibles, setVisibles] = useState(animer ? 1 : blocs.length);

    useEffect(() => {
        if (!animer) {
            setVisibles(blocs.length);
            return;
        }
        let n = 1;
        setVisibles(1);
        onProgres();
        const pas = Math.max(60, Math.min(260, 1500 / blocs.length));
        const minuterie = window.setInterval(() => {
            n += 1;
            setVisibles(n);
            onProgres();
            if (n >= blocs.length) window.clearInterval(minuterie);
        }, pas);
        return () => window.clearInterval(minuterie);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [contenu, animer]);

    return (
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN}>
            {blocs.slice(0, visibles).join("\n\n")}
        </ReactMarkdown>
    );
}

/** Fenêtre de confirmation avant la suppression d'une conversation : choix « Non » ou « Oui ». */
function ConfirmationSuppression({
    titre,
    occupe,
    onOui,
    onNon,
}: {
    titre: string;
    occupe: boolean;
    onOui: () => void;
    onNon: () => void;
}) {
    const fenetre = useRef<HTMLDivElement>(null);
    const non = useRef<HTMLButtonElement>(null);
    const surNon = useRef(onNon);
    surNon.current = onNon;

    useEffect(() => {
        const precedent = document.activeElement as HTMLElement | null;
        non.current?.focus();
        const clavier = (e: KeyboardEvent) => {
            if (e.key === "Escape") {
                surNon.current();
                return;
            }
            if (e.key !== "Tab" || !fenetre.current) return;
            const boutons = Array.from(fenetre.current.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"));
            if (boutons.length === 0) return;
            const premier = boutons[0];
            const dernier = boutons[boutons.length - 1];
            if (e.shiftKey && document.activeElement === premier) {
                e.preventDefault();
                dernier.focus();
            } else if (!e.shiftKey && document.activeElement === dernier) {
                e.preventDefault();
                premier.focus();
            }
        };
        document.addEventListener("keydown", clavier);
        return () => {
            document.removeEventListener("keydown", clavier);
            precedent?.focus?.();
        };
    }, []);

    return createPortal(
        <div
            className="modale-fond"
            onMouseDown={(e) => {
                if (e.target === e.currentTarget && !occupe) onNon();
            }}
        >
            <div className="modale" ref={fenetre} role="alertdialog" aria-modal="true" aria-labelledby="ia-modale-titre" aria-describedby="ia-modale-texte">
                <span className="modale-icone" aria-hidden="true">
                    <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v5M14 11v5" />
                    </svg>
                </span>
                <h2 id="ia-modale-titre">Supprimer cette conversation ?</h2>
                <p id="ia-modale-texte">« {titre} » sera supprimée définitivement. Cette action est irréversible.</p>
                <div className="modale-actions">
                    <button ref={non} type="button" className="bouton bouton-secondaire" onClick={onNon} disabled={occupe}>
                        Non
                    </button>
                    <button type="button" className="bouton bouton-danger" onClick={onOui} disabled={occupe}>
                        {occupe && <span className="chargeur" aria-hidden="true" />}
                        {occupe ? "Suppression…" : "Oui, supprimer"}
                    </button>
                </div>
            </div>
        </div>,
        document.body,
    );
}

export default function AssistantIA() {
    const [conversations, setConversations] = useState<Conversation[]>([]);
    const [currentConvId, setCurrentConvId] = useState<string | null>(null);
    const [messages, setMessages] = useState<MessageUI[]>([]);
    const [input, setInput] = useState("");
    const [loading, setLoading] = useState(false);
    const [aide, setAide] = useState(false);
    const [menuOuvert, setMenuOuvert] = useState(false);
    const [copie, setCopie] = useState<number | null>(null);
    const [aSupprimer, setASupprimer] = useState<Conversation | null>(null);
    const [suppressionEnCours, setSuppressionEnCours] = useState(false);
    const [questionEnCours, setQuestionEnCours] = useState<string | null>(null);
    const [params, setParams] = useSearchParams();
    const racineRef = useRef<HTMLDivElement>(null);
    const filRef = useRef<HTMLDivElement>(null);
    const saisieRef = useRef<HTMLTextAreaElement>(null);
    const demarre = useRef(false);

    useEffect(() => {
        if (demarre.current) return;
        demarre.current = true;
        void chargerConversations();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    useEffect(() => {
        // Au chargement de la page, l'assistant occupe tout l'écran.
        const minuterie = window.setTimeout(() => racineRef.current?.scrollIntoView({ block: "start", behavior: "smooth" }), 80);
        return () => window.clearTimeout(minuterie);
    }, []);
    useEffect(() => {
        const fil = filRef.current;
        if (!fil) return;
        // Accueil : on voit le début. Conversation : on suit le dernier message.
        if (messages.length === 0) fil.scrollTo({ top: 0 });
        else fil.scrollTo({ top: fil.scrollHeight, behavior: "smooth" });
    }, [messages, loading]);
    useEffect(() => {
        const zone = saisieRef.current;
        if (!zone) return;
        zone.style.height = "auto";
        zone.style.height = `${Math.min(zone.scrollHeight, 160)}px`;
    }, [input]);

    async function chargerConversations() {
        try {
            const convs = await getConversations();
            setConversations(convs);
            const question = params.get("q");
            if (question) {
                // Arrivée depuis un lien « Demander à l'assistant » : nouvelle conversation et question posée.
                const conv = await nouvelleConversation();
                setParams({}, { replace: true });
                if (conv) await poser(question, conv.public_id);
            } else if (convs.length > 0) {
                await selectionnerConversation(convs[0].public_id);
            } else {
                await nouvelleConversation();
            }
        } catch (e) {
            console.error("Erreur chargement", e);
        }
    }

    async function selectionnerConversation(public_id: string) {
        setCurrentConvId(public_id);
        setMenuOuvert(false);
        setAide(false);
        setLoading(true);
        try {
            const conv = await getConversation(public_id);
            setMessages(conv.messages || []);
        } catch (e) {
            console.error("Erreur chargement conversation", e);
        } finally {
            setLoading(false);
        }
    }

    async function nouvelleConversation(): Promise<Conversation | null> {
        setLoading(true);
        setMenuOuvert(false);
        setAide(false);
        try {
            const conv = await createConversation();
            setConversations((prev) => [conv, ...prev]);
            setCurrentConvId(conv.public_id);
            setMessages([]);
            return conv;
        } catch (e) {
            console.error("Erreur création", e);
            return null;
        } finally {
            setLoading(false);
        }
    }

    async function confirmerSuppression() {
        if (!aSupprimer) return;
        const cible = aSupprimer;
        setSuppressionEnCours(true);
        try {
            await deleteConversation(cible.public_id);
            const restantes = conversations.filter((c) => c.public_id !== cible.public_id);
            setConversations(restantes);
            setASupprimer(null);
            if (currentConvId === cible.public_id) {
                if (restantes.length > 0) await selectionnerConversation(restantes[0].public_id);
                else await nouvelleConversation();
            }
        } catch (e) {
            console.error("Erreur suppression", e);
            setASupprimer(null);
        } finally {
            setSuppressionEnCours(false);
        }
    }

    async function poser(texte: string, convId: string | null) {
        const msg = texte.trim();
        if (!msg || !convId) return;
        setAide(false);
        setMessages((prev) => [...prev, { role: "user", contenu: msg, cree_le: new Date().toISOString() }]);
        setLoading(true);
        setQuestionEnCours(msg);
        try {
            const debut = Date.now();
            const reponse = await sendMessage(convId, msg);
            const reste = REFLEXION_MIN_MS - (Date.now() - debut);
            if (reste > 0) await new Promise((resolve) => window.setTimeout(resolve, reste));
            setMessages((prev) => [
                ...prev,
                {
                    id: reponse.message_id,
                    role: "ia",
                    contenu: reponse.reply,
                    outils_appelés: reponse.outils_appelés,
                    avis: null,
                    anime: true,
                    cree_le: new Date().toISOString(),
                },
            ]);
            setConversations((prev) =>
                prev.map((c) => (c.public_id === convId && c.titre === "Nouvelle conversation" ? { ...c, titre: msg.slice(0, 40) } : c)),
            );
        } catch (e) {
            const detail = e instanceof Error ? e.message : "Erreur de communication avec l'assistant.";
            setMessages((prev) => [...prev, { role: "ia", contenu: detail, cree_le: new Date().toISOString() }]);
        } finally {
            setLoading(false);
            setQuestionEnCours(null);
        }
    }

    function defiler() {
        const fil = filRef.current;
        if (fil) fil.scrollTo({ top: fil.scrollHeight });
    }

    async function evaluer(index: number, valeur: 1 | -1) {
        const message = messages[index];
        if (!message || message.id === undefined) return;
        const nouvelle = message.avis === valeur ? 0 : valeur;
        const precedent = message.avis ?? null;
        setMessages((prev) => prev.map((m, i) => (i === index ? { ...m, avis: nouvelle === 0 ? null : nouvelle } : m)));
        try {
            await envoyerAvis(message.id, nouvelle);
        } catch (e) {
            console.error("Erreur avis", e);
            setMessages((prev) => prev.map((m, i) => (i === index ? { ...m, avis: precedent } : m)));
        }
    }

    function envoyerSaisie() {
        if (loading || !input.trim()) return;
        const texte = input;
        setInput("");
        void poser(texte, currentConvId);
    }

    function suggerer(question: string) {
        if (loading) return;
        void poser(question, currentConvId);
    }

    function choisir(exemple: { texte: string; envoyer: boolean }) {
        if (exemple.envoyer) {
            suggerer(exemple.texte);
        } else {
            setInput(exemple.texte);
            setAide(false);
            saisieRef.current?.focus();
        }
    }

    async function copier(index: number, texte: string) {
        try {
            await navigator.clipboard.writeText(texte);
            setCopie(index);
            window.setTimeout(() => setCopie(null), 1500);
        } catch {
            // Copie impossible (navigateur ou contexte non sécurisé) : rien à faire.
        }
    }

    const dernier = messages[messages.length - 1];
    const apresListe =
        !loading && dernier?.role === "ia" && !!dernier.outils_appelés?.some((o: any) => o.outil === "agent_consultation");
    const vide = messages.length === 0 && !loading;
    const titreCourant = conversations.find((c) => c.public_id === currentConvId)?.titre ?? "Nouvelle conversation";

    const exemples = (
        <div className="ia-groupes">
            {GROUPES.map((g) => (
                <div className="ia-groupe" key={g.titre}>
                    <h3>{g.titre}</h3>
                    {g.exemples.map((e) => (
                        <button type="button" className="ia-exemple" key={e.texte} onClick={() => choisir(e)}>
                            {"affichage" in e && e.affichage ? e.affichage : e.texte}
                        </button>
                    ))}
                </div>
            ))}
        </div>
    );

    return (
        <div className="ia" ref={racineRef}>
            <aside className={`ia-lateral ${menuOuvert ? "ouvert" : ""}`} aria-label="Historique des conversations">
                <button type="button" className="ia-nouveau" onClick={() => void nouvelleConversation()}>
                    <span aria-hidden="true">＋</span> Nouvelle discussion
                </button>
                <p className="ia-historique-titre">Historique</p>
                <div className="ia-liste">
                    {conversations.map((c) => (
                        <div
                            key={c.public_id}
                            className={`ia-conv ${currentConvId === c.public_id ? "active" : ""}`}
                            onClick={() => void selectionnerConversation(c.public_id)}
                        >
                            <span>{c.titre}</span>
                            <button
                                type="button"
                                title="Supprimer la conversation"
                                aria-label="Supprimer la conversation"
                                onClick={(e) => {
                                    e.stopPropagation();
                                    setASupprimer(c);
                                }}
                            >
                                ✕
                            </button>
                        </div>
                    ))}
                </div>
            </aside>

            <section className="ia-principal">
                <header className="ia-haut">
                    <button type="button" className="ia-btn-doux ia-menu-mobile" onClick={() => setMenuOuvert((o) => !o)} aria-label="Afficher l'historique">
                        ☰
                    </button>
                    <span className="ia-logo" aria-hidden="true">
                        JD
                    </span>
                    <div style={{ minWidth: 0 }}>
                        <h1>Assistant JDoc</h1>
                        <p>{titreCourant}</p>
                    </div>
                    <div className="ia-haut-actions">
                        <button type="button" className={`ia-btn-doux ${aide ? "actif" : ""}`} onClick={() => setAide((a) => !a)}>
                            Guide d'utilisation <span className="ia-pastille" aria-hidden="true">?</span>
                        </button>
                    </div>
                </header>

                <div className="ia-fil" role="log" aria-live="polite" ref={filRef}>
                    <div className="ia-colonne">
                        {vide && (
                            <div className="ia-accueil">
                                <div className="ia-logo" aria-hidden="true">
                                    JD
                                </div>
                                <h2>Comment puis-je vous aider ?</h2>
                                <p>
                                    Je consulte les documents JDoc selon vos droits d'accès, je les exporte en Word ou PDF et je vous guide dans le circuit de validation, du dépôt
                                    à la publication.
                                </p>
                                {exemples}
                                <p className="ia-astuce">Écrivez une phrase naturelle, comme à un collègue : je comprends de nombreuses formulations. Si je ne comprends pas, je vous propose des phrases proches.</p>
                            </div>
                        )}

                        {!vide && aide && (
                            <div className="ia-accueil" style={{ textAlign: "left" }}>
                                <div className="ia-aide-entete">
                                    <span>Que puis-je faire pour vous ?</span>
                                    <button type="button" className="ia-btn-doux" onClick={() => setAide(false)}>
                                        Fermer
                                    </button>
                                </div>
                                {exemples}
                                <p className="ia-astuce">Les exemples avec « … » se complètent dans la zone de saisie (titre, numéro ou mot du document).</p>
                            </div>
                        )}

                        {messages.map((m, i) =>
                            m.role === "user" ? (
                                <div className="ia-msg user" key={i}>
                                    <div className="ia-bulle-user">{m.contenu}</div>
                                </div>
                            ) : (
                                <div className="ia-msg" key={i}>
                                    <span className="ia-logo" aria-hidden="true">
                                        JD
                                    </span>
                                    <div className="ia-contenu">
                                        <div className="ia-md">
                                            <ReponseMarkdown contenu={m.contenu} anime={!!m.anime} onProgres={defiler} />
                                        </div>
                                        <div className="ia-actions">
                                            <button type="button" onClick={() => void copier(i, m.contenu)}>
                                                {copie === i ? "✓ Copié" : "Copier"}
                                            </button>
                                            {m.id !== undefined && (
                                                <>
                                                    <button
                                                        type="button"
                                                        className={m.avis === 1 ? "actif" : ""}
                                                        aria-pressed={m.avis === 1}
                                                        title="Réponse utile"
                                                        onClick={() => void evaluer(i, 1)}
                                                    >
                                                        👍
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className={m.avis === -1 ? "actif" : ""}
                                                        aria-pressed={m.avis === -1}
                                                        title="Réponse pas utile"
                                                        onClick={() => void evaluer(i, -1)}
                                                    >
                                                        👎
                                                    </button>
                                                </>
                                            )}
                                        </div>
                                    </div>
                                </div>
                            ),
                        )}

                        {loading && !vide && <Reflexion question={questionEnCours} />}
                    </div>
                </div>

                <div className="ia-bas">
                    <div className="ia-puces">
                        {apresListe && (
                            <>
                                <button type="button" className="ia-puce export" onClick={() => suggerer("Exporte-les en Word")}>
                                    📄 Exporter en Word
                                </button>
                                <button type="button" className="ia-puce export" onClick={() => suggerer("Exporte-les en PDF")}>
                                    📕 Exporter en PDF
                                </button>
                            </>
                        )}
                        {SUGGESTIONS.map((s) => (
                            <button key={s.libelle} type="button" className="ia-puce" disabled={loading} onClick={() => suggerer(s.question)}>
                                {s.libelle}
                            </button>
                        ))}
                    </div>
                    <div className="ia-saisie">
                        <textarea
                            ref={saisieRef}
                            rows={1}
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                                    e.preventDefault();
                                    envoyerSaisie();
                                }
                            }}
                            placeholder="Écrivez comme vous parleriez… (Entrée pour envoyer, Maj+Entrée pour un retour à la ligne)"
                            aria-label="Votre message"
                        />
                        <button type="button" className="ia-envoi" onClick={envoyerSaisie} disabled={loading || !input.trim()} aria-label="Envoyer">
                            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                                <path d="M12 19V5M5 12l7-7 7 7" />
                            </svg>
                        </button>
                    </div>
                    <p className="ia-note">L'assistant répond selon vos droits d'accès. Les exports contiennent la fiche d'information du document, pas le fichier original.</p>
                </div>
            </section>

            {aSupprimer && (
                <ConfirmationSuppression
                    titre={aSupprimer.titre}
                    occupe={suppressionEnCours}
                    onOui={() => void confirmerSuppression()}
                    onNon={() => setASupprimer(null)}
                />
            )}
        </div>
    );
}