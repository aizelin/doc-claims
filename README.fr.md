<div align="center">

# doc-claims

**Français** · [English](README.md)

**Pour que les chiffres de votre documentation restent vrais.**<br/>
Chaque chiffre cité est relié à la commande qui le recalcule.

[![Licence : Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-283272)
![Dépendances : aucune](https://img.shields.io/badge/d%C3%A9pendances%20python-aucune-2e7d32)

[Pourquoi](#pourquoi) · [Démarrage rapide](#démarrage-rapide) · [Configuration](#configuration) · [Utilisation](#utilisation) · [Sûreté](#sûreté) · [Limites](#limites) · [Contribuer](#contribuer)

</div>

---

## Pourquoi

Un README annonce « 150 modules » ou « 24 règles ». Le code avance, la phrase reste, et personne ne le voit. `doc-claims` fait de chacun de ces chiffres un contrôle : une commande qui recalcule le nombre, la valeur annoncée et une tolérance. L'outil lance les commandes, compare, affiche un tableau et sort avec le code 1 si un chiffre a dérivé.

<p align="center">
  <img alt="Fonctionnement de doc-claims : pour chaque affirmation, contrôle des fichiers et de la liste blanche, exécution de la commande, puis comparaison du premier nombre affiché avec la valeur attendue ; la phrase du document n'est relue qu'avec check_quotes" src="docs/img/how-it-works.fr.svg" width="640">
</p>

C'est un seul fichier Python, qui n'utilise que la bibliothèque standard.

## Démarrage rapide

Il faut Python 3.11 ou plus récent (pour `tomllib`) et les programmes de vos commandes. Sous Windows, `grep`, `wc` et les autres viennent avec [Git for Windows](https://git-scm.com/).

```sh
git clone https://github.com/aizelin/doc-claims.git
cd doc-claims/examples
python ../doc_claims.py claims.toml --lang en
```

```text
id                expected  actual  state
functions               3       3  OK
data-lines              4       4  OK
wrong-on-purpose       10       3  ECART
3 claims, 1 mismatch(es)
```

La troisième affirmation est fausse exprès : le code de sortie est donc 1. Sans `--lang en`, les libellés sont en français.

Pour l'utiliser dans un projet, copiez `doc_claims.py` dans le dépôt et écrivez un `claims.toml` à côté de la documentation.

## Configuration

```toml
[settings]                 # facultatif
allow = ["grep", "wc"]     # remplace la liste blanche par défaut
check_quotes = true        # false par défaut : cherche aussi `quote` dans `file`

[vars]                     # facultatif : fichiers utilisés sous la forme {nom}
summary = "build/summary.txt"

[[claim]]
id = "modules"             # nom unique, utilisé par --only
file = "docs/overview.md"  # où le chiffre est cité
quote = "150 modules"      # le texte cité
expected = 150
tol = 0                    # tolérance absolue facultative, 0 par défaut
cmd = "grep -E '^built' {summary}"
format = "en"              # facultatif : lecture de `1,234` dans la sortie, "en" ou "fr"
unit = "modules"           # facultatif : texte qui doit suivre le nombre dans la sortie
```

Les chemins partent de `--root`. Une clé inconnue, un `id` en double ou un fichier sans `[[claim]]` est une erreur.

Le premier nombre affiché par `cmd` est comparé à `expected`, sans arrondi. L'affirmation passe si `|obtenu - attendu| <= tol`.
`12 480`, `1,234,567`, `1_000`, `5,83`, `1e-05` et `0xff` sont lus comme des nombres ; le `8` de `T8` ne l'est pas. `1,234` seul
se lit de deux façons : c'est une erreur sans `format`.

Dans une commande, `{nom}` est remplacé par le chemin donné dans `[vars]`, ou par la variable d'environnement `DOC_CLAIMS_NOM`. Si le fichier n'existe pas, l'affirmation est `SKIP`. Un nom déclaré nulle part est une erreur ; `nom = ""` dans `[vars]` le déclare sans valeur : l'affirmation est `SKIP` tant que l'environnement n'en donne pas. `{{nom}}` est le texte `{nom}` lui-même.

## Utilisation

```text
python doc_claims.py CLAIMS.toml [--root DIR] [--only ID] [--allow CMD] [--strict] [--json] [--lang fr|en]
```

| Option | Sens |
|---|---|
| `--root DIR` | dossier où les commandes s'exécutent (par défaut : dossier courant) |
| `--only ID` | ne contrôle que cette affirmation (répétable) |
| `--allow CMD` | ajoute une commande à la liste blanche (répétable) |
| `--strict` | un `SKIP` fait échouer le contrôle |
| `--json` | sortie pour programme : `total`, `failures`, `skipped`, `claims[]` avec `id`, `expected`, `got`, `status` |
| `--lang fr\|en` | langue de la sortie texte (`fr` par défaut) |

| État | Sens | Fait échouer |
|---|---|:-:|
| `OK` | le chiffre est encore vrai, à la tolérance près | non |
| `ECART` | le chiffre ne correspond plus | **oui** |
| `ERREUR` | la commande a échoué ou dépassé 120 s, ou sa sortie n'a aucun nombre, un nombre ambigu ou des lignes qui se contredisent | **oui** |
| `PERIME` | avec `check_quotes` : la citation n'est plus dans le document, ou donne un autre nombre | **oui** |
| `REFUS` | commande refusée par la liste blanche | **oui** |
| `SKIP` | un fichier nécessaire manque | seulement avec `--strict` |

Le code de sortie est 1 si au moins une affirmation échoue, 2 si la configuration est inutilisable, sinon 0 : la commande s'utilise telle quelle dans un hook Git ou une intégration continue.

## Sûreté

Les commandes sont contrôlées avant d'être lancées :

- aucun shell ne les exécute : `doc_claims.py` découpe lui-même la commande en mots et lance chaque programme directement. Il connaît les mots, les guillemets, `\`, `|` et les motifs de fichiers `*`, `?`, `[...]` ;
- tout le reste de ce qu'un shell interpréterait est refusé : `;`, `&`, `||`, `<`, `>`, parenthèses, accolades, sauts de ligne, commentaires, `~` mis pour un dossier, et hors des apostrophes l'accent grave et `$` suivi d'un nom ou d'un crochet ;
- chaque segment d'un tube commence par une commande de la liste blanche. Par défaut : `grep wc git python python3 tr sort uniq head tail cut` ;
- `git` est limité à `ls-files log rev-list grep show cat-file`, et `python` à `python -c` ; `python` et `python3` désignent l'interpréteur qui exécute `doc_claims.py` ;
- les options par lesquelles `sort`, `uniq` et `git` écrivent un fichier ou lancent un autre programme sont refusées (`sort -o`, `uniq ENTRÉE SORTIE`, `git grep -O`, `git log --output`).

Une commande qui échoue donne `ERREUR` même si elle a affiché un nombre, où que ce soit dans le tube. `grep` sans résultat n'est pas un échec. Les programmes s'exécutent l'un après l'autre, chacun sur toute la sortie du précédent.

Sous Windows, ce sont les programmes de Git Bash qui servent, pas ceux de WSL. Un script `bash` constant les lance et reçoit les arguments dans un fichier. `DOC_CLAIMS_BASH` désigne un autre `bash.exe`.

> [!WARNING]
> Ce contrôle protège des accidents, ce n'est pas un bac à sable. Ne lancez que des configurations de confiance.

Ce qu'il n'arrête pas :

- la configuration choisit elle-même sa liste blanche : la lancer, c'est exécuter du code. Ne lancez pas celle d'une pull request que vous n'avez pas relue ;
- `python -c` exécute n'importe quel code, et il est dans la liste blanche par défaut. Pour un contrôle plus strict, donnez un `allow` sans `python` ni `python3` ;
- un programme ajouté à la liste blanche est accepté avec toutes ses options (`awk`, `find -exec`, `sed` peuvent lancer des programmes ou écrire des fichiers) ;
- les programmes permis peuvent lire tout fichier que vous pouvez lire, et sont cherchés dans votre `PATH` ;
- `git` suit votre configuration Git (filtres `textconv`, par exemple).

## Limites

- Seuls des nombres sont comparés, et seulement le premier affiché par la commande. `3 100` est lu 3100 : choisissez une colonne de `wc` avec `cut` ou une option.
- Sans `check_quotes`, `file` et `quote` sont indicatifs : l'outil ne vérifie pas que la phrase est encore dans le document.
- Les unités ne sont pas converties.
- Avec `check_quotes`, une citation à plusieurs nombres passe si l'un d'eux est le nombre attendu, et une citation sans chiffre (« vingt règles ») est seulement cherchée.
- Une commande est arrêtée après 120 s, ou si un programme écrit plus de 500 Mo.
- Sans `--strict`, un `SKIP` ne fait pas échouer le contrôle. Lisez le tableau si un fichier manquant compte pour vous.

## Contribuer

Signalements et correctifs sont bienvenus : voir [CONTRIBUTING.md](CONTRIBUTING.md) (en anglais). Les tests ne demandent que Python, `git` et `bash` :

```sh
python -m unittest discover -s tests
```

Signalez les problèmes de sécurité en privé, comme l'explique [SECURITY.md](SECURITY.md). Pour citer l'outil : [CITATION.cff](CITATION.cff).

## Projet lié

`doc-claims` vient d'[Aizelin](https://github.com/aizelin/aizelin), un ordinateur RISC-V formellement vérifié.

## Licence

[Apache License 2.0](LICENSE). Voir [NOTICE](NOTICE).
