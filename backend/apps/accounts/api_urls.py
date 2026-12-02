from django.urls import path

from . import api, api_mdp, api_mdp_secondaire, api_mfa, api_photo

urlpatterns = [
    path("csrf/", api.CsrfView.as_view(), name="api-csrf"),
    path("login/", api.ConnexionView.as_view(), name="api-login"),
    path("logout/", api.DeconnexionView.as_view(), name="api-logout"),
    path("moi/", api.MoiView.as_view(), name="api-moi"),
    path("photo/", api_photo.MaPhotoView.as_view(), name="api-photo-moi"),
    path("photo/<int:pk>/", api_photo.PhotoUtilisateurView.as_view(), name="api-photo-utilisateur"),
    path("compte/", api_mdp.CompteView.as_view(), name="api-compte"),
    path("mfa/activation/", api_mfa.ActivationView.as_view(), name="api-mfa-activation"),
    path(
        "mfa/activation/confirmer/",
        api_mfa.ActivationConfirmerView.as_view(),
        name="api-mfa-activation-confirmer",
    ),
    path("mfa/verifier/", api_mfa.VerifierView.as_view(), name="api-mfa-verifier"),
    path("mfa/annuler/", api_mfa.AnnulerView.as_view(), name="api-mfa-annuler"),
    path(
        "mot-de-passe-secondaire/configurer/",
        api_mdp_secondaire.ConfigurerView.as_view(),
        name="api-mdp-secondaire-configurer",
    ),
    path(
        "mot-de-passe-secondaire/verifier/",
        api_mdp_secondaire.VerifierView.as_view(),
        name="api-mdp-secondaire-verifier",
    ),
    path(
        "mot-de-passe-secondaire/annuler/",
        api_mdp_secondaire.AnnulerView.as_view(),
        name="api-mdp-secondaire-annuler",
    ),
    path(
        "mot-de-passe-secondaire/changer/",
        api_mdp_secondaire.ChangerMotDePasseSecondaireView.as_view(),
        name="api-mdp-secondaire-changer",
    ),
    path("mot-de-passe/changer/", api_mdp.ChangerMotDePasseView.as_view(), name="api-mdp-changer"),
    path("mot-de-passe/verifier/", api_mdp.VerifierLienView.as_view(), name="api-mdp-verifier"),
    path("mot-de-passe/definir/", api_mdp.DefinirMotDePasseView.as_view(), name="api-mdp-definir"),
]
