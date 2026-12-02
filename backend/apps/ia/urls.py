from django.urls import path

from . import api

urlpatterns = [
    path("conversations/", api.ConversationsListView.as_view(), name="ia-conversations"),
    path("conversations/<uuid:public_id>/", api.ConversationDetailView.as_view(), name="ia-conversation-detail"),
    path("conversations/<uuid:public_id>/supprimer/", api.ConversationDeleteView.as_view(), name="ia-conversation-delete"),
    path("export/", api.ExportView.as_view(), name="ia-export"),
]