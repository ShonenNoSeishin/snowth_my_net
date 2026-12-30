# La version portable : un audit depuis un ordinateur portable

[English](../en/portable.md)

Un dossier à copier sur un ordinateur Windows ou Linux : pas de Docker, pas de droits
d'administrateur, rien d'installé. Chaque audit est une *mission* : un fichier chiffré, ouvert
avec son mot de passe.

## La lancer

* **Windows** : double-cliquez sur `snowth-portable.cmd`.
* **Linux** : `./snowth-portable.sh`.

Le navigateur s'ouvre sur la page d'accueil. Le premier démarrage a besoin du réseau, une fois :
il télécharge [uv](https://docs.astral.sh/uv/) (vérifié par une empreinte SHA-256 écrite dans le
script), un Python et les bibliothèques de `uv.lock` (chacune vérifiée par son empreinte), dans
`.portable/` du dossier, environ 200 Mo. Ensuite, tout marche hors ligne. Faites ce premier
démarrage avant d'aller sur site, et de nouveau si le dossier a changé de place.

Le scan de services demande [nmap](https://nmap.org/download.html) installé sur l'ordinateur ;
tout le reste marche sans lui.

## Une mission

1. **Nouvelle mission** : un nom, un mot de passe (12 caractères au moins), les plages, les
   switchs de départ, les identifiants SNMP. La première collecte part aussitôt, puis une toutes
   les dix minutes.
2. L'interface est l'interface habituelle, avec un onglet **Mission** :
   * *Exporter un zip* écrit la synthèse et tous les fichiers dans `exports/` ;
   * *Enregistrer et fermer* remet tout dans le fichier chiffré, pour y revenir plus tard ;
   * **Terminer l'audit** demande le mot de passe, exporte un dernier zip, le relit, puis efface
     la mission : données, identifiants, fichier chiffré. Si l'export échoue, rien n'est effacé.

Une intégration (Docker, Proxmox VE) revient désactivée quand on rouvre sa mission : activez-la
après un coup d'œil à son adresse. N'ouvrez la mission de quelqu'un d'autre que si vous lui faites
confiance : elle est refusée si elle contient de quoi exécuter quelque chose, mais c'est elle qui
choisit les plages interrogées.

Le mot de passe n'est gardé nulle part : perdu, la mission est perdue. Le nom d'une mission est
celui de son fichier, que peut lire quiconque tient l'ordinateur : préférez un code au nom d'un
client. Le zip d'un export n'est pas chiffré : c'est ce que vous remettez.

## La mettre à jour

Le bas de la page de départ montre la version. **Chercher une mise à jour** demande la dernière
version publiée, et seulement quand vous cliquez : rien n'est envoyé, rien n'est vérifié en
arrière-plan. Sans Internet, copiez les fichiers d'une version (`manifest.json`, `manifest.sig`,
`snowth-portable.zip`) dans un dossier `updates` à côté de `snowth-portable.cmd` : ils sont
utilisés à la place.

Une version n'est installée que si elle est signée avec la clé que cette copie connaît, si elle
est plus récente et si elle contient exactement les fichiers signés. Le programme s'arrête
ensuite : relancez-le. Le premier démarrage après une mise à jour peut demander le réseau, quand
les bibliothèques ont changé.

**Revenir à la version …**, sur la même page, remet la version précédente. Si la nouvelle ne
démarre même pas : `snowth-portable.cmd --rollback` (`./snowth-portable.sh --rollback`). Une mise
à jour interrompue, par une coupure de courant par exemple, est annulée au démarrage suivant. Les
missions et les exports ne sont jamais touchés ; mais une mission ouverte avec une version plus
récente peut ne plus s'ouvrir avec une ancienne.

## Ce qui est protégé, et ce qui ne l'est pas

| | |
|---|---|
| Le fichier de mission (`missions/<name>.snowth`) | AES-256-GCM, clé dérivée par scrypt (128 Mio). Un octet changé est refusé. |
| Les identifiants SNMP tapés dans le formulaire | Dans ce fichier et en mémoire seulement, jamais en clair sur le disque. |
| Les données d'une mission ouverte | Linux : en mémoire (`/dev/shm` ; le système peut les mettre dans le swap, chiffrez-le donc). Windows : un dossier que Windows chiffre pour votre compte (EFS), si l'édition le permet. Sinon un dossier temporaire en clair : l'onglet Mission le dit, et c'est alors BitLocker qui les protège. |
| Les pages | Sur `127.0.0.1` seulement, derrière un lien à jeton aléatoire, puis le mot de passe de la mission. |

Ouverte, une mission est enregistrée dans la minute après chaque changement, et une dernière fois
quand la fenêtre se ferme ou que l'ordinateur s'éteint. Ce qu'un plantage a laissé est effacé au
démarrage suivant.

Un ordinateur perdu, missions fermées, ne livre que leurs noms. Un ordinateur déjà contrôlé par
quelqu'un d'autre ne protège rien tant qu'une mission est ouverte.
