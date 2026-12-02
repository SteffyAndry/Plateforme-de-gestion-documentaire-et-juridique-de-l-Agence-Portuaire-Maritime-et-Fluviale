"""Validateurs de mot de passe propres à JDoc APMF (cahier des charges §22)."""

from django.core.exceptions import ValidationError


class DiversiteCaracteresValidator:
    """Refuse les mots de passe qui n'utilisent que très peu de caractères différents.

    Complète les validateurs de Django : « aaaaaaaaaaaaaaaa » respecte la longueur minimale
    et n'est pas dans la liste des mots de passe courants, mais il est trivial à deviner.
    """

    def __init__(self, minimum=6):
        self.minimum = minimum

    def validate(self, password, user=None):
        if len(set(password)) < self.minimum:
            raise ValidationError(
                f"Ce mot de passe contient trop peu de caractères différents "
                f"({self.minimum} au moins sont attendus).",
                code="mot_de_passe_peu_divers",
            )

    def get_help_text(self):
        return f"Votre mot de passe doit contenir au moins {self.minimum} caractères différents."

class LongueurMaximaleValidator:
    def __init__(self, max_length=12):
        self.max_length = max_length

    def validate(self, password, user=None):
        if len(password) > self.max_length:
            raise ValidationError(
                f"Le mot de passe ne peut pas dépasser {self.max_length} caractères.",
                code="mot_de_passe_trop_long",
            )

    def get_help_text(self):
        return f"Le mot de passe ne peut pas dépasser {self.max_length} caractères."
