import { envoyer, lire } from "./api";

export interface Message {
    id?: number;
    role: "user" | "ia";
    contenu: string;
    outils_appelés?: any[];
    avis?: number | null;
    cree_le: string;
}

export interface Conversation {
    public_id: string;
    titre: string;
    messages?: Message[];
}

export async function getConversations(): Promise<Conversation[]> {
    return lire<Conversation[]>("/api/ia/conversations/");
}

export async function createConversation(titre: string = "Nouvelle conversation"): Promise<Conversation> {
    return envoyer<Conversation>("/api/ia/conversations/", { titre }, "POST") as Promise<Conversation>;
}

export async function getConversation(public_id: string): Promise<Conversation> {
    return lire<Conversation>(`/api/ia/conversations/${public_id}/`);
}

export async function sendMessage(
    public_id: string,
    message: string,
): Promise<{ reply: string; outils_appelés?: any[]; message_id?: number }> {
    return envoyer<{ reply: string; outils_appelés?: any[]; message_id?: number }>(
        `/api/ia/conversations/${public_id}/`,
        { message },
        "POST",
    ) as Promise<{ reply: string; outils_appelés?: any[]; message_id?: number }>;
}

export async function deleteConversation(public_id: string): Promise<void> {
    await envoyer<void>(`/api/ia/conversations/${public_id}/supprimer/`, undefined, "DELETE");
}

/** Avis sur une réponse : 1 = utile, -1 = pas utile, 0 = retirer l'avis. */
export async function envoyerAvis(message_id: number, avis: 1 | -1 | 0): Promise<void> {
    await envoyer<{ avis: number | null }>(`/api/ia/messages/${message_id}/avis/`, { avis }, "POST");
}