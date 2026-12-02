import uuid
from django.conf import settings
from django.db import models

class ConversationIA(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations_ia")
    titre = models.CharField(max_length=255, blank=True, default="Nouvelle conversation")
    creee_le = models.DateTimeField(auto_now_add=True)
    mise_a_jour_le = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["-mise_a_jour_le"]
        verbose_name = "conversation IA"

class MessageIA(models.Model):
    ROLE_USER = "user"
    ROLE_IA = "ia"
    conversation = models.ForeignKey(ConversationIA, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=[(ROLE_USER, "Utilisateur"), (ROLE_IA, "IA")])
    contenu = models.TextField()
    outils_appelés = models.JSONField(null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["cree_le"]
        verbose_name = "message IA"
