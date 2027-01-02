# CreaCrafKit PrintGuard — guide rapide en français

[English](../README.md) · [العربية](../README.ar.md)

PrintGuard vérifie localement les PDF destinés à l'impression : format de
coupe, fond perdu, marges, polices incorporées, résolution effective des
images et autres indicateurs. Il ne garantit pas l'acceptation par KDP ni
la conformité PDF/X. Aucun compte ni service payant n'est nécessaire.

## Installation

La version publiée est disponible sur PyPI. Pour les fonctions en
développement, utiliser une copie du dépôt et Python 3.11 ou plus récent.

```sh
python -m pip install creacrafkit-printguard
printguard check --profile coloring-book --format json book.pdf
printguard check --profile kdp-paperback --trim 8.5x8.5 book.pdf
```

## Analyse visuelle expérimentale (version de développement)

Depuis la copie du dépôt :

```sh
python -m pip install ".[coloring]"
printguard visual book.pdf --mode coloring --line-art --dpi 200 --format json
```

Les indicateurs de zones fermées, petites régions, ouvertures possibles,
épaisseur locale et similitude des miniatures sont des heuristiques.
Ils ne remplacent ni la revue humaine ni une épreuve imprimée.

## Sécurité et corrections

La commande `fix` crée une copie ; ne jamais utiliser le PDF source comme
destination. Utiliser un nouveau nom de sortie et conserver une sauvegarde.
Pour un fichier inconnu, isoler le processus au niveau du système : les
limites internes et le processus de rendu séparé ne sont pas un bac à sable
sécurisé. Consultez [SECURITY.md](../SECURITY.md) pour les risques connus.

Codes de sortie : 0 = vérification terminée sans erreur bloquante,
1 = erreurs détectées (ou avertissements en mode strict),
2 = erreur d'entrée, d'utilisation ou analyse incomplète.

Pour un livre en arabe, vérifier les règles du distributeur : le profil
KDP RTL ne permet pas de publier un livre papier en arabe. Le guide KDP
officiel et les spécifications de l'imprimeur restent les références.

[Utilisation](usage.md) · [Profils](profiles.md) · [Analyse visuelle](visual.md) · [Limites](limitations.md)

Licence : [MIT](../LICENSE). Ce guide résume les fonctions et limites ;
il ne traduit pas encore l'intégralité des rapports et de la documentation.
