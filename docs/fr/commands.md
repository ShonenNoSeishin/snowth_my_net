# Commandes

Toutes les commandes de `snowth_my_net`, ce qu'elles font et leurs options. Les options viennent
de l'aide du programme lui-même, et un test échoue quand une commande manque dans cette page. Les
clés qu'elles lisent sont dans la [référence de configuration](config.md) ; ce qu'il faut taper
quand quelque chose manque est dans les [diagnostics](diagnostics.md).

## Lancer une commande

Avec Docker Compose, tapez-la dans le conteneur `web` ou `snowth`, qui partagent leurs fichiers :

```bash
docker compose exec web snowth_my_net <commande>        # une commande qui affiche
docker compose exec -T web snowth_my_net <commande>     # dans un tube ou un script : sans terminal
docker compose exec -it web snowth_my_net tui           # l'interface en terminal en demande un
```

Sans Docker, c'est la même commande sans le préfixe. Ces options appartiennent à toutes les
commandes et se placent avant leur nom :

| Option | Effet |
|---|---|
| `-c`, `--config` | le fichier de configuration ; par défaut `$SNOWTH_CONFIG`, `./snowth_my_net.yml`, puis `/etc/snowth_my_net/config.yml` |
| `--state-dir`, `--output-dir` | remplacent `general.state_dir` et `general.output_dir` |
| `--json` | affiche une sortie lisible par une machine sur stdout |
| `--log-level` | `debug`, `info`, `warning` ou `error` |
| `--log-file` | écrit aussi le journal dans ce fichier |
| `-q`, `--quiet` | seulement les avertissements et erreurs sur stderr |

Le code de sortie vaut 0 quand tout s'est bien passé, 1 quand quelque chose a échoué en partie, 2
pour un problème de configuration, 3 quand l'état est verrouillé par un autre écrivain, et 130
quand la commande a été interrompue. Une commande qui écrit attend le verrou de l'état, jusqu'à
`general.lock_wait`.

## Mettre en place

| Commande | Ce qu'elle fait | Options |
|---|---|---|
| `setup` | le formulaire d'installation, servi une seule fois en local : écrit la configuration, un fichier par secret, `.env` et le compte admin (`install.sh` le lance pour vous) | `--dir`, `--mode`, `--listen`, `--port`, `--public-port`, `--hostnames`, `--timezone`, `--uid`, `--gid`, `--language`, `--open` |
| `update` | vérifier, préparer ou annuler une version signée ; `update.sh` et l'édition portable la lancent pour vous | `--check` (par défaut), `--prepare`, `--swap`, `--rollback`, `--repair`, `--state`, `--from`, `--dir`, `--edition` |
| `init` | écrit un exemple de configuration commenté | `--output`, `--force` |
| `check` | diagnostique la configuration, les identifiants et la prise en charge des MIB de chaque équipement ; elle les interroge | `--quick` (une requête par MIB), `--save` (retenir les identifiants qui marchent), des adresses |
| `version` | affiche la version | |

## Collecter et exporter

| Commande | Ce qu'elle fait | Options |
|---|---|---|
| `discover` | identifie les équipements, depuis les amorces et le balayage, sans collecter leurs tables | `--device`, `--dry-run` |
| `collect` | interroge chaque équipement et met à jour l'état | `--device` (une adresse), `--no-hooks` |
| `export` | écrit les fichiers CSV, JSON et les cartes | `--only devices,nodes,links,snapshot,map`, `--no-hooks` |
| `push` | envoie les fichiers exportés aux cibles de push | `--target`, `--file`, `--wait`, `--dry-run`, `--no-hooks` |
| `run` | collecte, exporte et pousse d'un seul geste | `--no-collect`, `--no-push`, `--wait`, `--no-hooks` |
| `names ask` | demande son nom à chaque nœud via `names.probe`, réponses mises en cache | `--force` (redemander quoi que dise le cache), `--scheduled` (sortir aussitôt quand les noms sont désactivés) |
| `cron print` | affiche les lignes de crontab générées depuis `schedule:` | `--format` (`crontab`, `cron.d`, `supercronic`) |
| `health` | échoue quand la dernière collecte réussie est trop ancienne | `--max-age` (par exemple `30m`) |

## Regarder ce qu'il sait

| Commande | Ce qu'elle fait | Options |
|---|---|---|
| `show devices` | l'inventaire, avec son type et la règle qui l'a décidé | |
| `show nodes` | les adresses MAC et où elles se trouvent | `--limit`, `--filter` |
| `show links` | les liens physiques trouvés en LLDP et CDP | `--filter` |
| `show runs` | les dernières collectes et leur état | `--limit` |
| `show uplinks` | les ports tenus pour des uplinks, par preuve ou par supposition, et les MAC que chacun laisse sans position | `--filter` |
| `show scans` | les ports ouverts trouvés par le dernier scan de chaque adresse | `--filter` |
| `show excluded` | les MAC que la liste des nœuds écarte, et pourquoi | `--filter` |
| `show tables` | ce que chaque table SNMP a rendu sur chaque équipement à la dernière collecte | `--filter` |
| `explain` | pourquoi une MAC, ou les MAC d'une IP, sont où elles sont : chaque observation, les ports écartés, les trois noms d'hôte | une MAC ou une IP |
| `tui` | ouvre l'interface de gestion en terminal | |

## Diagnostiquer

| Commande | Ce qu'elle fait | Options |
|---|---|---|
| `probe` | teste des OID à la main sur un équipement : des préréglages, ou des OID numériques | `--get`, `--walk`, `--limit`, `--all` |
| `audit` | liste les équipements interrogés qui répondent à une communauté SNMP connue de tous (`general.weak_communities`, `public` par défaut), pour que le gestionnaire la change ; le résultat s'affiche sur la page SNMP ; code 1 si certains répondent | aucune |
| `scan` | scanne des adresses avec `nmap` et garde les ports ouverts de chacune ; un réseau d'au plus 1024 hôtes est accepté | `--profile` (`quick`, `common`, `all`), des adresses ou des réseaux |
| `dns check` | demande une résolution inverse aux résolveurs configurés et dit lequel a répondu | des adresses |
| `dns probe` | demande son nom à un hôte, en NetBIOS, LLMNR et mDNS, et montre chaque réponse | des adresses |

## Changer ce qu'il sait

| Commande | Ce qu'elle fait | Options |
|---|---|---|
| `node name` | donne un nom à une MAC, conservé d'une collecte à l'autre ; sans texte, il est oublié | une MAC, puis le texte |
| `node describe` | donne une description à une MAC | une MAC, puis le texte |
| `node reset` | oublie toutes les observations MAC et ARP ; équipements, liens et noms restent | `--yes` est obligatoire |
| `dns flush` | oublie les résolutions de noms en cache | `--misses-only` garde les noms déjà trouvés |
| `device` | ajoute ou retire une adresse interrogée ; `set`, `unset` et `show` ses réglages ; `export-settings` et `import-settings` les emportent ailleurs | |
| `custom` | collecteurs personnalisés : `list`, `show`, `test`, `import`, `export`, `delete` | |
| `report` | rapports personnalisés : `list`, `fields`, `show`, `preview`, `run`, `export`, `import`, `delete` | |
| `hooks` | programmes lancés après une collecte, un export, un push ou un rapport : `list`, `test` | |

## Servir et entretenir

| Commande | Ce qu'elle fait | Options |
|---|---|---|
| `services` | `scan` : trouver les services des hôtes (scan de ports, puis les règles ; `services.enabled`) ; `show` : les lister ; `label ADDRESS:PORT APPLICATION` : dire à quelle application l'un appartient ; `depend` / `undepend` : déclarer ou retirer une dépendance entre services | `--category`, `--kind` (`path` ou `hub`), `--name`, `--force` (scanner une fois même si `services.enabled` est désactivé), `--scheduled` (seulement quand l'heure est venue : ce que le planificateur lance toutes les demi-heures), des adresses |
| `portable` | la page d'accueil de la version portable : des missions, chacune un fichier chiffré ([portable.md](portable.md)) ; `snowth-portable.cmd` et `snowth-portable.sh` la lancent | `--dir`, `--port`, `--language`, `--no-browser` |
| `docker-proxy` | répondre exactement à `GET /containers/json` et `GET /info` d'un socket Docker, élagués des environnements, montages et étiquettes, et refuser tout autre appel (le profil Compose `docker-inventory` le lance) | `--listen`, `--port`, `--socket` |
| `integrations` | `list` : les intégrations (Docker, Podman, Proxmox VE), activées ou non, vérifiées ou non ; `read` : les lire maintenant (chaque collecte lit aussi celles qui sont activées) | le nom de l'une d'elles |
| `web` | sert l'interface web | `--bind`, `--port`, `--trusted-proxy`, `--hash-password` (affiche l'empreinte d'un mot de passe, pour un compte dont le mot de passe vit dans un fichier) |
| `web passwd` | règle sur place le mot de passe d'un compte web | le compte, s'il y en a plusieurs |
| `oui-update` | rafraîchit la base des constructeurs depuis l'IEEE | `--from-file` (fichiers CSV récupérés avant) |
