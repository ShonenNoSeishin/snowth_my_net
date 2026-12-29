# Intégrations : Docker, Podman, Proxmox VE

[English](../en/integrations.md)

Le SNMP dit ce que voit le réseau : équipements, ports, adresses MAC. Les systèmes qui font
tourner les charges de travail en savent davantage : quel conteneur écoute sur quel port, quelle
VM a quelle adresse. Une intégration lit cet inventaire, en lecture seule, avec un identifiant à
elle, et la page *Conteneurs et VM* le montre. Les ports d'un conteneur deviennent aussitôt des
services : l'image dont il est issu les nomme avec certitude, sans qu'un paquet lui soit envoyé.

Chaque collecte lit les intégrations activées, dans le même processus. *Lire maintenant* sur la
page, ou `snowth_my_net integrations read`, les lit tout de suite.

## En ajouter une depuis l'interface

Sur la page *Conteneurs et VM*, en admin (avec `web.actions`), *Gérer les intégrations*
redemande le mot de passe (quinze minutes, comme pour la page SNMP) ; puis *Ajouter une
intégration* :

1. Choisissez le type et tapez l'adresse, puis *Suivant*.
2. Pour une adresse `https://`, la page montre le certificat que présente le serveur : son
   empreinte SHA-256, à qui il a été délivré, jusqu'à quand. Comparez l'empreinte avec celle du
   serveur lui-même (la page dit où la lire), puis choisissez :
   * **Faire confiance à ce certificat, et à lui seul** — pour un certificat auto-signé
     (Proxmox VE d'origine). Tout autre certificat est refusé avant que rien ne soit envoyé.
   * **Signé par une autorité connue** — vérifié comme le ferait un navigateur.
   * **Ne pas vérifier le certificat** — déconseillé : qui se trouve entre cet hôte et le
     serveur peut lire le jeton. L'intégration est alors marquée *certificat NON vérifié* sur la
     page et dans le journal à chaque lecture.
3. Donnez-lui un nom et, pour Proxmox VE, le jeton API. Le jeton est écrit dans
   `integration_secrets/<name>` du répertoire d'état (mode 600) et n'est plus jamais affiché.

Elle est lue aussitôt. Chaque ligne dit ensuite quand elle a été lue et comment, avec *Lire
maintenant*, *Désactiver* et, pour une intégration ajoutée là, *Supprimer*. Une intégration de la
configuration peut aussi y être désactivée ; ses réglages restent dans le fichier.

## Proxmox VE

Un jeton API en lecture seule :

```bash
pveum user add snowth@pve --comment "snowth_my_net, lecture seule"
pveum acl modify / --users snowth@pve --roles PVEAuditor
pveum user token add snowth@pve snowth --privsep 1        # affiche le secret une seule fois
pveum acl modify / --tokens 'snowth@pve!snowth' --roles PVEAuditor
```

Le jeton s'écrit `snowth@pve!snowth=<secret>`. Un jeton à privilèges séparés obtient ce que
l'utilisateur et le jeton ont tous deux reçu, d'où les deux ACL. Ce qui est lu : les nœuds, chaque
VM et conteneur LXC avec son état et son pool ; les adresses d'un conteneur LXC ; celles d'une VM
par son agent invité QEMU quand elle en a un et que le jeton peut l'interroger (`VM.Monitor` en
Proxmox VE 8, `VM.GuestAgent.Audit` en 9) — sinon les MAC de sa configuration, qui suffisent à la
retrouver dans les tables ARP.

Sur un cluster partagé entre plusieurs clients, donnez les rôles sur un pool (`/pool/<name>`)
plutôt que sur `/`, pour que le snowth d'un client ne lise jamais les VM d'un autre.

Dans la configuration plutôt que sur la page :

```yaml
integrations:
  proxmox:
    - name: pve
      url: https://192.0.2.50:8006
      token_file: proxmox_token              # dans general.secrets_dir, mode 600
      fingerprint: "AB:CD:…:EF:01"           # openssl x509 -in /etc/pve/local/pve-ssl.pem -noout -fingerprint -sha256
```

## Docker et Podman

**Le socket Docker vaut root sur son hôte**, monté en lecture seule ou non : qui l'atteint peut
lancer un conteneur privilégié. Ne le donnez jamais directement à snowth. Un proxy de socket
généraliste qui autorise « containers » ne suffit pas non plus : il laisse passer
`GET /containers/<id>/json`, dont la réponse contient toutes les variables d'environnement d'un
conteneur (mots de passe, jetons). La pile Compose fournit le sien (`snowth_my_net docker-proxy`) :
il répond exactement à `GET /containers/json` et `GET /info`, élagués des environnements, montages
et étiquettes, refuse tout le reste, tourne sous `SNOWTH_UID` avec le groupe docker de l'hôte
(`DOCKER_GID` dans `.env`), sur un réseau interne que seuls snowth et l'interface rejoignent :

```bash
docker compose --profile docker-inventory up -d
```

puis ajoutez une intégration Docker à l'adresse `http://docker-proxy:2375`, avec l'adresse de
l'hôte pour y rattacher les ports publiés. Pour un autre hôte, exposez son moteur en TLS avec un
certificat client (`https://host:2376`, `ca_file`, `cert_file`, `key_file`), ou faites tourner le
même proxy là-bas derrière un pare-feu. L'API compatible de Podman (`podman system service`)
répond aux mêmes appels.

Quand une image est reconstruite, Docker liste les conteneurs issus de l'ancienne par une
empreinte (`sha256:…`). Le nom est alors lu sur le conteneur lui-même ; le proxy le fait de son
côté et ne transmet que le nom.

Des étiquettes d'un conteneur, seuls le projet et le service Compose sont gardés : les autres
contiennent des chemins de l'hôte et des détails de construction qu'un rapport n'a pas à porter.

## Ce qui est gardé

La table `workloads` de l'état : type (conteneur, VM, LXC, hôte), nom, l'hôte sur lequel il
tourne, état, image ou système, projet Compose ou pool Proxmox, adresses, ports. Une charge que
sa source ne liste plus est montrée comme disparue après deux jours et oubliée après trente.
`workloads.csv` et la synthèse du réseau les portent.
