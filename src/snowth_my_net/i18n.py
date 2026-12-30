"""Strings of the terminal interface and of ``explain``, in English and French."""

from __future__ import annotations

import os

# key -> (English, French)
STRINGS: dict[str, tuple[str, str]] = {
    # application
    "app.subtitle": ("read-only network mapper", "cartographie réseau en lecture seule"),
    "status.failed": ("no device has answered yet · last try {when}",
                      "aucun équipement n'a encore répondu · dernier essai {when}"),
    "status.never": ("no collect yet", "aucune collecte pour l'instant"),
    "status.last": ("last collect {when} · {status} · {ok}/{total} reachable",
                    "dernière collecte {when} · {status} · {ok}/{total} joignables"),
    "status.running": ("collect running", "collecte en cours"),
    "creds.error": ("Credentials cannot be read: {error}. Browsing works, SNMP actions are "
                    "disabled until it is fixed.",
                    "Identifiants illisibles : {error}. La consultation fonctionne, les actions "
                    "SNMP sont désactivées tant que ce n'est pas corrigé."),
    # tabs
    "tab.devices": ("Devices", "Équipements"),
    "tab.runs": ("Runs", "Collectes"),
    "tab.nodes": ("Nodes", "Nœuds"),
    "tab.links": ("Links", "Liens"),
    "tab.extensions": ("Extensions", "Extensions"),
    "tab.reports": ("Reports", "Rapports"),
    "key.new_report": ("New report", "Nouveau rapport"),
    "key.export_report": ("Export", "Exporter"),
    "key.export": ("Export", "Exporter"),
    "key.reload": ("Reload data", "Recharger les données"),
    "col.source": ("Source", "Source"),
    "col.format": ("Format", "Format"),
    "col.schedule": ("Schedule", "Planification"),
    "col.push": ("Push", "Envoi"),
    "col.title": ("Title", "Titre"),
    "rep.none": ("No report yet. Press n to build one: pick a dataset, tick columns, add "
                 "filters and watch the preview.",
                 "Aucun rapport. Appuyez sur n pour en construire un : choisissez un jeu de "
                 "données, cochez les colonnes, ajoutez des filtres et regardez l'aperçu."),
    "rep.count": ("{count} report(s) — ⏎ open · n new · x export · del delete a report created "
                  "here", "{count} rapport(s) — ⏎ ouvrir · n nouveau · x exporter · suppr "
                  "supprimer un rapport créé ici"),
    "rep.title_new": ("New report", "Nouveau rapport"),
    "rep.title_edit": ("Report {name}", "Rapport {name}"),
    "rep.from_file": ("Defined in {origin}: changes are previewed and exported here but must be "
                      "saved in that file (or saved here under another name).",
                      "Défini dans {origin} : les modifications sont prévisualisées et exportées "
                      "ici mais doivent être enregistrées dans ce fichier (ou ici sous un autre "
                      "nom)."),
    "rep.name": ("Name", "Nom"),
    "rep.report_title": ("Title", "Titre"),
    "rep.source": ("Data", "Données"),
    "rep.sql_source": ("SQL query (read-only)", "Requête SQL (lecture seule)"),
    "rep.unknown": ("unknown", "inconnu"),
    "rep.format": ("Format", "Format"),
    "rep.limit": ("Row limit", "Limite de lignes"),
    "rep.no_limit": ("none", "aucune"),
    "rep.schedule": ("Schedule (cron)", "Planification (cron)"),
    "rep.allow_empty": ("Write when empty", "Écrire si vide"),
    "rep.columns": ("Columns", "Colonnes"),
    "rep.filters": ("Filters (all must match)", "Filtres (tous doivent correspondre)"),
    "rep.add_filter": ("+ Add a filter", "+ Ajouter un filtre"),
    "rep.field": ("field", "champ"),
    "rep.value": ("value (list: a, b)", "valeur (liste : a, b)"),
    "rep.sort": ("Sort", "Tri"),
    "rep.sort_placeholder": ("vendor, -last_seen  (- = descending)",
                             "vendor, -last_seen  (- = décroissant)"),
    "rep.sql": ("SQL query", "Requête SQL"),
    "rep.sql_tables": ("Tables: {tables}. Helpers: iso(time), age_days(time), now().",
                       "Tables : {tables}. Fonctions : iso(temps), age_days(temps), now()."),
    "rep.push": ("Push to", "Envoyer vers"),
    "rep.export": ("Export now", "Exporter maintenant"),
    "rep.preview_invalid": ("Preview paused: fix the definition (see below the form).",
                            "Aperçu en pause : corrigez la définition (voir sous le formulaire)."),
    "rep.preview_count": ("Preview: {shown} of {total} row(s)",
                          "Aperçu : {shown} ligne(s) sur {total}"),
    "rep.preview_limited": ("the file keeps the first {limit}",
                            "le fichier garde les {limit} premières"),
    "rep.name_required": ("Give the report a name (lowercase letters, digits, - and _).",
                          "Donnez un nom au rapport (minuscules, chiffres, - et _)."),
    "rep.file_name": ("{name} is defined in an extension file: choose another name.",
                      "{name} est défini dans un fichier d'extension : choisissez un autre nom."),
    "rep.exists": ("A report named {name} already exists.",
                   "Un rapport nommé {name} existe déjà."),
    "rep.saved": ("{name} saved.", "{name} enregistré."),
    "rep.schedule_hint": ("Its schedule becomes active once the crontab is regenerated "
                          "(snowth_my_net cron print, or restart the container).",
                          "Sa planification devient active quand la crontab est régénérée "
                          "(snowth_my_net cron print, ou redémarrage du conteneur)."),
    "rep.empty": ("{name} has no row: nothing written (tick “Write when empty” to write it "
                  "anyway).", "{name} n'a aucune ligne : rien n'est écrit (cochez « Écrire si "
                  "vide » pour l'écrire quand même)."),
    "rep.written": ("Wrote {path} ({rows} row(s))", "{path} écrit ({rows} ligne(s))"),
    "rep.confirm_push": ("Also push the report to {targets}?",
                         "Envoyer aussi le rapport vers {targets} ?"),
    "rep.file_delete": ("{name} comes from {origin}: edit or delete it in that file.",
                        "{name} vient de {origin} : modifiez-le ou supprimez-le dans ce fichier."),
    "rep.confirm_delete": ("Delete the report {name}? Files already written are kept.",
                           "Supprimer le rapport {name} ? Les fichiers déjà écrits sont gardés."),
    "op.eq": ("equals", "égal à"),
    "op.ne": ("differs from", "différent de"),
    "op.contains": ("contains", "contient"),
    "op.not_contains": ("does not contain", "ne contient pas"),
    "op.startswith": ("starts with", "commence par"),
    "op.endswith": ("ends with", "finit par"),
    "op.regex": ("matches regex", "correspond à la regex"),
    "op.gt": ("greater than", "plus grand que"),
    "op.ge": ("at least", "au moins"),
    "op.lt": ("less than", "plus petit que"),
    "op.le": ("at most", "au plus"),
    "op.empty": ("is empty", "est vide"),
    "op.not_empty": ("is not empty", "n'est pas vide"),
    "op.in": ("is one of", "est parmi"),
    "op.not_in": ("is none of", "n'est aucun de"),
    "op.older_than": ("older than (7d, 12h)", "plus ancien que (7d, 12h)"),
    "op.newer_than": ("newer than (7d, 12h)", "plus récent que (7d, 12h)"),
    "tab.custom": ("Custom", "Personnalisé"),
    "custom.none": ("No custom value for this device. Create a collector from the OID tester "
                    "(“Save as custom OID”) or in extensions/*.yml.",
                    "Aucune valeur personnalisée pour cet équipement. Créez un collecteur depuis "
                    "le testeur d'OID (« Enregistrer comme OID personnalisé ») ou dans "
                    "extensions/*.yml."),
    "col.collector": ("COLLECTOR", "COLLECTEUR"),
    "col.index": ("INDEX", "INDEX"),
    "col.column": ("VALUE NAME", "NOM"),
    "col.value": ("VALUE", "VALEUR"),
    "col.kind": ("KIND", "TYPE"),
    "col.scope": ("APPLIES TO", "S'APPLIQUE À"),
    "col.origin": ("ORIGIN", "ORIGINE"),
    "col.description": ("DESCRIPTION", "DESCRIPTION"),
    "ext.count": ("{count} collector(s) — ⏎ details, del deletes a collector created here",
                  "{count} collecteur(s) — ⏎ détails, suppr supprime un collecteur créé ici"),
    "ext.origin_tui": ("created in the interface", "créé dans l'interface"),
    "ext.all": ("all devices", "tous les équipements"),
    "ext.file_delete": ("{name} comes from {origin}: edit or delete it in that file.",
                        "{name} vient de {origin} : modifiez-le ou supprimez-le dans ce fichier."),
    "ext.confirm_delete": ("Delete the collector {name} and the values it read?",
                           "Supprimer le collecteur {name} et les valeurs lues ?"),
    "ext.deleted": ("{name} deleted", "{name} supprimé"),
    "ext.last_pass": ("last pass {when}: {status}", "dernier passage {when} : {status}"),
    "save.button": ("Save as custom OID", "Enregistrer comme OID personnalisé"),
    "save.title": ("New custom collector", "Nouveau collecteur personnalisé"),
    "save.nothing": ("Run a successful test first (a preset or an OID).",
                     "Lancez d'abord un test réussi (préréglage ou OID)."),
    "save.enterprise": ("The vendor sub-tree preset cannot be saved: test a precise OID.",
                        "Le préréglage « sous-arbre du constructeur » ne peut pas être "
                        "enregistré : testez un OID précis."),
    "save.name": ("Name", "Nom"),
    "save.column": ("Value name", "Nom de la valeur"),
    "save.type": ("Interpret as", "Interpréter comme"),
    "save.scope": ("Read on", "Lire sur"),
    "save.description": ("Description", "Description"),
    "save.scope_device": ("this device only ({address})", "cet équipement seulement ({address})"),
    "save.scope_vendor": ("every {vendor} device", "tous les équipements {vendor}"),
    "save.scope_type": ("every {type}", "tous les équipements de type {type}"),
    "save.scope_all": ("every device", "tous les équipements"),
    "save.what": ("{kind} of {count} value(s): {oids}", "{kind} de {count} valeur(s) : {oids}"),
    "save.exists": ("A collector named {name} already exists.",
                    "Un collecteur nommé {name} existe déjà."),
    "save.done": ("{name} saved; it will be read at the next collect (c to collect now).",
                  "{name} enregistré ; il sera lu à la prochaine collecte (c pour collecter "
                  "maintenant)."),
    "tab.neighbors": ("Neighbors", "Voisins"),
    "col.local_device": ("LOCAL DEVICE", "ÉQUIPEMENT"),
    "col.local_port": ("LOCAL PORT", "PORT LOCAL"),
    "col.remote_device": ("REMOTE DEVICE", "ÉQUIPEMENT DISTANT"),
    "col.remote_port": ("REMOTE PORT", "PORT DISTANT"),
    "col.protocol": ("PROTOCOL", "PROTOCOLE"),
    "col.caps": ("CAPABILITIES", "CAPACITÉS"),
    "col.role": ("PORT ROLE", "RÔLE DU PORT"),
    "links.count": ("{count} link(s); phones and stations are hidden",
                    "{count} lien(s) ; téléphones et postes masqués"),
    "neighbors.none": ("No LLDP/CDP neighbor known for this device.",
                       "Aucun voisin LLDP/CDP connu pour cet équipement."),
    "role.access": ("access", "accès"),
    "role.uplink": ("uplink", "uplink"),
    "remote.polled": ("polled", "interrogé"),
    "remote.not_polled": ("not polled", "non interrogé"),
    "nodes.placeholder": ("Search a MAC, IP, DNS name, switch, port, VLAN, vendor…",
                          "Chercher une MAC, IP, nom DNS, switch, port, VLAN, constructeur…"),
    "nodes.count": ("{shown} of {total} rows — ⏎ explains where a MAC is and why",
                    "{shown} lignes sur {total} — ⏎ explique où est une MAC et pourquoi"),
    "nodes.local.hide": ("without the locally administered MACs",
                         "sans les MAC administrées localement"),
    "nodes.local.only": ("only the locally administered MACs (private addresses; nothing merged)",
                         "seulement les MAC administrées localement (adresses privées ; "
                         "rien n'est fusionné)"),
    "nodes.truncated": ("only the first {limit} rows are shown; refine the search",
                        "seules les {limit} premières lignes sont affichées ; "
                        "affinez la recherche"),
    "col.mac": ("MAC", "MAC"),
    "col.dns": ("DNS NAME", "NOM DNS"),
    "col.switch": ("SWITCH", "SWITCH"),
    "col.port": ("PORT", "PORT"),
    "col.vlan": ("VLAN", "VLAN"),
    "explain.title": ("Why is {mac} here?", "Pourquoi {mac} est-elle ici ?"),
    "tab.identity": ("Identity", "Identité"),
    "tab.settings": ("Settings", "Réglages"),
    "tab.tester": ("OID tester", "Testeur d'OID"),
    "tab.last": ("Last collect", "Dernière collecte"),
    # bindings
    "key.quit": ("Quit", "Quitter"),
    "key.help": ("Help", "Aide"),
    "key.open": ("Open", "Ouvrir"),
    "key.filter": ("Filter", "Filtrer"),
    "key.collect_all": ("Collect all", "Tout collecter"),
    "key.collect_one": ("Collect", "Collecter"),
    "key.add": ("Add", "Ajouter"),
    "key.remove": ("Remove", "Retirer"),
    "key.refresh": ("Refresh", "Rafraîchir"),
    "key.local_macs": ("Local MACs", "MAC locales"),
    "key.back": ("Back", "Retour"),
    "key.save": ("Save", "Enregistrer"),
    # devices table
    "col.name": ("NAME", "NOM"),
    "col.hostname.manual": ("MANUAL HOSTNAME", "NOM D'HÔTE MANUEL"),
    "col.hostname.dns": ("DNS HOSTNAME", "NOM D'HÔTE DNS"),
    "col.hostname.probe": ("NETBIOS HOSTNAME", "NOM D'HÔTE NETBIOS"),
    "col.ip": ("IP", "IP"),
    "col.type": ("TYPE", "TYPE"),
    "col.vendor": ("VENDOR", "CONSTRUCTEUR"),
    "col.model": ("MODEL", "MODÈLE"),
    "col.status": ("STATUS", "ÉTAT"),
    "col.os": ("OS", "SYSTÈME"),
    "col.file": ("FILE", "FICHIER"),
    "col.size": ("BYTES", "OCTETS"),
    "col.written": ("WRITTEN", "ÉCRIT LE"),
    "col.seen": ("LAST SEEN", "VU LE"),
    "filter.placeholder": ("Filter by name, IP, type, vendor, model…",
                           "Filtrer par nom, IP, type, constructeur, modèle…"),
    "devices.empty": ("No device yet. Press [b]a[/b] to add one, or [b]c[/b] to collect the seeds "
                      "of config.yml.",
                      "Aucun équipement. [b]a[/b] pour en ajouter un, ou [b]c[/b] pour collecter "
                      "les points de départ de config.yml."),
    "devices.legend": ("✎ type set by hand · ⚙ type from config.yml · ? no sure evidence",
                       "✎ type réglé à la main · ⚙ type de config.yml · ? pas de preuve sûre"),
    "st.ok": ("ok", "ok"),
    "st.partial": ("partial", "partiel"),
    "st.failed": ("silent", "muet"),
    "st.never": ("not polled yet", "jamais interrogé"),
    # runs
    "col.run": ("RUN", "N°"),
    "col.command": ("COMMAND", "COMMANDE"),
    "col.started": ("STARTED", "DÉBUT"),
    "col.duration": ("DURATION", "DURÉE"),
    "col.result": ("RESULT", "RÉSULTAT"),
    "col.devices": ("DEVICES", "ÉQUIPEMENTS"),
    # identity
    "id.name": ("Name", "Nom"),
    "id.address": ("Address", "Adresse"),
    "id.sysname": ("sysName", "sysName"),
    "id.descr": ("Description", "Description"),
    "id.vendor": ("Vendor", "Constructeur"),
    "id.model": ("Model", "Modèle"),
    "id.serial": ("Serial", "Numéro de série"),
    "id.os": ("Operating system", "Système"),
    "id.mac": ("Base MAC", "MAC de base"),
    "id.location": ("Location", "Emplacement"),
    "id.contact": ("Contact", "Contact"),
    "id.credential": ("SNMP credential", "Identifiant SNMP"),
    "id.driver": ("Vendor driver", "Driver constructeur"),
    "id.type": ("Type", "Type"),
    "id.why": ("Why this type", "Pourquoi ce type"),
    "id.no_type": ("empty — no sure evidence; set it by hand in Settings",
                   "vide — pas de preuve sûre ; réglable à la main dans Réglages"),
    "id.seen": ("Last seen", "Vu pour la dernière fois"),
    "id.never": ("This device never answered.", "Cet équipement n'a jamais répondu."),
    "id.last_error": ("Last error", "Dernière erreur"),
    # settings
    "set.intro": ("The type is only a label: it never prevents a collection. ARP, MAC tables, "
                  "LLDP and CDP are always attempted, unless a function is set to [b]off[/b].",
                  "Le type n'est qu'une étiquette : il n'empêche aucune collecte. ARP, tables "
                  "MAC, LLDP et CDP sont toujours tentés, sauf fonction réglée sur [b]off[/b]."),
    "set.type": ("Type", "Type"),
    "set.name": ("Name in outputs", "Nom dans les sorties"),
    "set.credential": ("SNMP credential", "Identifiant SNMP"),
    "set.disabled": ("Do not poll", "Ne pas interroger"),
    "set.tolerate": ("Failure is not an error", "Panne tolérée"),
    "set.functions": ("Collected functions", "Fonctions collectées"),
    "set.snmp": ("SNMP tuning", "Réglages SNMP"),
    "set.max_repetitions": ("GETBULK size", "Taille GETBULK"),
    "set.pace_ms": ("Pause between requests (ms)", "Pause entre requêtes (ms)"),
    "set.use_bulk": ("Use GETBULK", "Utiliser GETBULK"),
    "set.auto": ("Automatic", "Automatique"),
    "set.auto_detected": ("Automatic — detected: {value}", "Automatique — détecté : {value}"),
    "set.auto_config": ("Default — config.yml: {value}", "Par défaut — config.yml : {value}"),
    "set.cred_order": ("Automatic (configuration order)", "Automatique (ordre de la config)"),
    "set.name_placeholder": ("sysName without domain", "sysName sans domaine"),
    "set.save": ("Save", "Enregistrer"),
    "set.reset": ("Back to automatic", "Revenir à l'automatique"),
    "set.saved": ("Settings saved", "Réglages enregistrés"),
    "set.nothing": ("Nothing changed", "Aucun changement"),
    "set.reset_done": ("Manual settings removed", "Réglages manuels retirés"),
    "src.manual": ("manual", "manuel"),
    "src.config": ("config.yml", "config.yml"),
    "src.default": ("default", "défaut"),
    "mode.auto": ("auto — try, silent if absent", "auto — tenter, silencieux si absent"),
    "mode.force": ("force — absence is an error", "force — absence = erreur"),
    "mode.off": ("off — never query", "off — ne jamais interroger"),
    "feat.entity": ("Chassis (ENTITY-MIB)", "Châssis (ENTITY-MIB)"),
    "feat.interfaces": ("Interfaces", "Interfaces"),
    "feat.ipaddr": ("Device IP addresses", "Adresses IP de l'équipement"),
    "feat.fdb": ("MAC tables (FDB)", "Tables MAC (FDB)"),
    "feat.arp": ("ARP tables", "Tables ARP"),
    "feat.lldp": ("LLDP neighbors", "Voisins LLDP"),
    "feat.cdp": ("CDP neighbors", "Voisins CDP"),
    "confirm.disable": ("Stop polling {name}? It stays in the inventory with its history.",
                        "Ne plus interroger {name} ? Il reste dans l'inventaire avec son "
                        "historique."),
    # tester
    "tester.presets": ("Presets — ★ suggested for the type",
                       "Préréglages — ★ proposés pour le type"),
    "tester.oid_placeholder": ("OID, e.g. 1.3.6.1.2.1.1.5.0", "OID, ex. 1.3.6.1.2.1.1.5.0"),
    "tester.run": ("Test", "Tester"),
    "tester.mode_auto": ("GET, else walk", "GET, sinon walk"),
    "tester.limit": ("rows", "lignes"),
    "tester.connecting": ("Connecting to {target}…", "Connexion à {target}…"),
    "tester.unreachable": ("Unreachable: {error}", "Injoignable : {error}"),
    "tester.running": ("{what}…", "{what}…"),
    "tester.result": ("{title} — {status}, {rows} row(s), {requests} request(s), {ms} ms",
                      "{title} — {status}, {rows} ligne(s), {requests} requête(s), {ms} ms"),
    "tester.truncated": ("stopped at {limit} rows per column",
                         "arrêt à {limit} lignes par colonne"),
    "tester.hint": ("Pick a preset, or type an OID and press Enter. Everything is read-only.",
                    "Choisissez un préréglage, ou tapez un OID puis Entrée. Tout est en lecture "
                    "seule."),
    "tester.bad_oid": ("Not a numeric OID: {text}", "Pas un OID numérique : {text}"),
    "tester.no_creds": ("SNMP actions are disabled: credentials cannot be read.",
                        "Actions SNMP désactivées : identifiants illisibles."),
    # last collect
    "last.function": ("FUNCTION", "FONCTION"),
    "last.status": ("STATUS", "ÉTAT"),
    "last.rows": ("ROWS", "LIGNES"),
    "last.time": ("TIME", "DURÉE"),
    "last.detail": ("DETAIL", "DÉTAIL"),
    "last.none": ("No collect for this device yet.", "Aucune collecte pour cet équipement."),
    "last.when": ("Collect of {when}", "Collecte du {when}"),
    # collect modal
    "collect.title_all": ("Collect — all devices", "Collecte — tous les équipements"),
    "collect.title_one": ("Collect — {target}", "Collecte — {target}"),
    "collect.busy": ("Another run holds the state: {error}",
                     "Une autre exécution tient l'état : {error}"),
    "type.switch": ("switch", "switch"),
    "type.router": ("router", "routeur"),
    "type.firewall": ("firewall", "pare-feu"),
    "type.wireless": ("wireless", "sans-fil"),
    "type.server": ("server", "serveur"),
    "type.printer": ("printer", "imprimante"),
    "type.facility": ("facility (power, cooling)", "infrastructure (énergie, climatisation)"),
    "type.other": ("other", "autre"),
    "collect.done": ("Finished: {status} — {devices} device(s), {reachable} reachable, "
                     "{failing} failing, {duration}s",
                     "Terminé : {status} — {devices} équipement(s), {reachable} joignable(s), "
                     "{failing} en échec, {duration} s"),
    "collect.close": ("Close", "Fermer"),
    "collect.running": ("Collecting… logs below", "Collecte en cours… journal ci-dessous"),
    # add / remove
    "add.title": ("Add a device", "Ajouter un équipement"),
    "add.placeholder": ("IP address, or IP:port", "Adresse IP, ou IP:port"),
    "add.hint": ("It will be polled at the next collect (or press c now).",
                 "Il sera interrogé à la prochaine collecte (ou c tout de suite)."),
    "add.invalid": ("Not a valid address: {error}", "Adresse invalide : {error}"),
    "add.excluded": ("{target} is inside discovery.exclude", "{target} est dans discovery.exclude"),
    "add.done": ("{target} added", "{target} ajouté"),
    "remove.confirm": ("Forget {name}? Its history and manual settings are deleted.",
                       "Oublier {name} ? Son historique et ses réglages manuels sont supprimés."),
    "remove.seed": ("{name} is a seed of config.yml and will come back. Prefer “Do not poll” "
                    "in its settings.",
                    "{name} est un point de départ de config.yml et reviendra. Préférez « Ne pas "
                    "interroger » dans ses réglages."),
    "remove.done": ("{name} forgotten", "{name} oublié"),
    "yes": ("Yes", "Oui"),
    "no": ("Cancel", "Annuler"),
    "ok": ("OK", "OK"),
    # help
    "help.title": ("snowth_my_net — help", "snowth_my_net — aide"),
    "help.body": (
        "[b]Everywhere[/b]\n"
        "  ?  this help        ctrl+p  command palette (themes…)        q  quit\n\n"
        "[b]Nodes[/b]\n"
        "  ⏎  explain a MAC    /  search\n"
        "  m  all · without · only the locally administered MACs\n\n"
        "[b]Devices[/b]\n"
        "  ⏎  open the device    /  filter    r  refresh\n"
        "  c  collect all        a  add       del  remove\n\n"
        "[b]Reports[/b]\n"
        "  ⏎  open the builder    n  new report    x  export    del  delete\n"
        "  In the builder: ctrl+s save · ctrl+e export now · ctrl+r reload data\n\n"
        "[b]Device[/b]\n"
        "  esc  back    c  collect this device    ctrl+s  save settings\n"
        "  Tabs: Identity · Settings · OID tester · Last collect\n\n"
        "[b]Good to know[/b]\n"
        "  • Everything snowth_my_net sends to devices is read-only (GET, GETNEXT, GETBULK).\n"
        "  • The type never blocks a collection: set functions to force/off instead.\n"
        "  • Settings made here win over config.yml and apply at once to the outputs.\n"
        "  • Secrets are never shown.",
        "[b]Partout[/b]\n"
        "  ?  cette aide        ctrl+p  palette de commandes (thèmes…)        q  quitter\n\n"
        "[b]Nœuds[/b]\n"
        "  ⏎  expliquer une MAC    /  chercher\n"
        "  m  toutes · sans · seulement les MAC administrées localement\n\n"
        "[b]Équipements[/b]\n"
        "  ⏎  ouvrir la fiche    /  filtrer    r  rafraîchir\n"
        "  c  tout collecter     a  ajouter    suppr  retirer\n\n"
        "[b]Rapports[/b]\n"
        "  ⏎  ouvrir le constructeur    n  nouveau rapport    x  exporter    suppr  supprimer\n"
        "  Dans le constructeur : ctrl+s enregistrer · ctrl+e exporter · ctrl+r recharger\n\n"
        "[b]Fiche équipement[/b]\n"
        "  échap  retour    c  collecter cet équipement    ctrl+s  enregistrer les réglages\n"
        "  Onglets : Identité · Réglages · Testeur d'OID · Dernière collecte\n\n"
        "[b]Bon à savoir[/b]\n"
        "  • Tout ce que snowth_my_net envoie aux équipements est en lecture seule (GET, "
        "GETNEXT, GETBULK).\n"
        "  • Le type ne bloque jamais une collecte : réglez les fonctions en force/off.\n"
        "  • Les réglages faits ici priment sur config.yml et s'appliquent aussitôt aux "
        "sorties.\n"
        "  • Les secrets ne sont jamais affichés."),
}


WEB = {
    # web interface: read-only, it shows the same views as the exports
    "web.title": ("snowth_my_net", "snowth_my_net"),
    "web.search": ("Filter… (/)", "Filtrer… (/)"),
    "web.shown": ("{shown} of {total}", "{shown} sur {total}"),
    "web.count": ("{total} row(s)", "{total} ligne(s)"),
    "web.truncated": ("first {limit} shown; use the exported file for the rest",
                      "les {limit} premières ; le fichier exporté contient le reste"),
    "web.tab.docs": ("Documentation", "Documentation"),
    "web.tab.files": ("Files", "Fichiers"),
    "web.no_devices": ("No device yet. Run a collect, then reload this page.",
                       "Aucun équipement. Lancez une collecte, puis rechargez cette page."),
    "web.no_nodes": ("No node yet: the MAC and ARP tables are read during a collect.",
                     "Aucun nœud : les tables MAC et ARP sont lues pendant une collecte."),
    "web.no_links": ("No link found: LLDP or CDP must be enabled on the devices.",
                     "Aucun lien : LLDP ou CDP doit être actif sur les équipements."),
    "web.no_runs": ("No run yet.", "Aucune collecte pour l'instant."),
    "web.no_files": ("No exported file yet. Run an export.",
                     "Aucun fichier exporté. Lancez un export."),
    "web.node_title": ("Node {mac}", "Nœud {mac}"),
    "web.back": ("Back", "Retour"),
    "web.read_only": ("Reads the state; never writes to a device.",
                      "Lit l'état ; n'écrit jamais sur un équipement."),
    "web.times": ("Times in {zone}; hover one for the stored UTC value",
                  "Heures en {zone} ; survolez-en une pour la valeur UTC stockée"),
    "web.not_found": ("Nothing here.", "Rien ici."),
    "web.files.bundle": ("Download everything (zip)", "Tout télécharger (zip)"),
    "web.start.title": ("First steps", "Premiers pas"),
    "web.start.credential": ("Declare an SNMP credential, on the SNMP page or in the "
                             "configuration.",
                             "Déclarer un identifiant SNMP, sur la page SNMP ou dans la "
                             "configuration."),
    "web.start.address": ("Give at least one address to poll: discovery.seeds, or by hand.",
                          "Donner au moins une adresse à interroger : discovery.seeds, ou à "
                          "la main."),
    "web.start.snmp_page": ("Add addresses on the SNMP page.",
                            "Ajouter des adresses sur la page SNMP."),
    "web.start.collect": ("Run a collect; this page fills in as it ends.",
                          "Lancer une collecte ; cette page se remplit quand elle se termine."),
    "web.readonly.why": ("Read-only: no account is declared, so nothing can be changed from "
                         "this page. To name devices, add addresses or run a collect, declare "
                         "one in the configuration:",
                         "Lecture seule : aucun compte n'est déclaré, rien ne peut donc être "
                         "changé depuis cette page. Pour nommer, ajouter des adresses ou lancer "
                         "une collecte, déclarez-en un dans la configuration :"),
    "web.readonly.then": ("then restart the interface: the first password is printed once on "
                          "its console.",
                          "puis redémarrez l'interface : le premier mot de passe est affiché "
                          "une fois sur sa console."),
    "advice.scope": ("give a credential a scope that covers it, or add the address by hand",
                     "donner à un identifiant une portée qui la couvre, ou ajouter l'adresse à "
                     "la main"),
    "advice.credential": ("declare a credential whose scope covers it",
                          "déclarer un identifiant dont la portée la couvre"),
    "advice.silent": ("check the community and the SNMP ACL of the device (it must allow this "
                      "host), or pin another credential on the SNMP page",
                      "vérifier la communauté et l'ACL SNMP de l'équipement (elle doit "
                      "autoriser cet hôte), ou épingler un autre identifiant sur la page SNMP"),
    "advice.allowed": ("add its network to the allowed ranges to follow it",
                       "ajouter son réseau aux plages autorisées pour le suivre"),
    "advice.no_mgmt": ("add its address by hand on the SNMP page if it should be polled",
                       "ajouter son adresse à la main sur la page SNMP s'il doit être "
                       "interrogé"),
    "advice.follow": ("set discovery.follow_neighbors to true",
                      "mettre discovery.follow_neighbors à true"),
    "advice.v3": ("check the SNMPv3 user, its keys and its protocols on the device",
                  "vérifier l'utilisateur SNMPv3, ses clés et ses protocoles sur l'équipement"),
    "reason.neighbor_scoped": (
        "address learned from a neighbour: only credentials with a scope are tried; add its "
        "network to a credential's scope, declare the device, or pin a credential to it by hand",
        "adresse apprise d'un voisin : seuls les identifiants qui ont une portée sont essayés ; "
        "ajoutez son réseau à la portée d'un identifiant, déclarez l'équipement, ou épinglez-lui "
        "un identifiant à la main"),
    "reason.no_credential": ("no credential in scope for this address",
                             "aucun identifiant dont la portée couvre cette adresse"),
    "reason.no_answer": ("no answer ({detail})", "pas de réponse ({detail})"),
    "reason.word.timeout": ("timeout", "délai dépassé"),
    "reason.no_mgmt": ("it announces no management address",
                       "il n'annonce aucune adresse d'administration"),
    "reason.endpoint": ("capabilities {caps}: a phone, a station or an endpoint is never polled",
                        "capacités {caps} : un téléphone, un poste ou un terminal n'est jamais "
                        "interrogé"),
    "reason.follow_off": ("discovery.follow_neighbors is off",
                          "discovery.follow_neighbors est désactivé"),
    "reason.outside": ("outside discovery.allowed", "hors des plages autorisées"),
    "reason.excluded": ("excluded", "exclue par discovery.exclude"),
    "reason.disabled": ("disabled by the configuration", "désactivé par la configuration"),
    "reason.run_timeout": ("run_timeout reached before this device could be polled",
                           "run_timeout atteint avant que cet équipement soit interrogé"),
    "setup.title": ("Set up snowth_my_net", "Installer snowth_my_net"),
    "setup.intro": (
        "One form, and the installer does the rest: the configuration, one file per secret, "
        "the admin account, then it starts the service. Nothing is written before every field "
        "is valid. This page is only reachable from this machine, through the link printed in "
        "the terminal.",
        "Un formulaire, et l'installeur fait le reste : la configuration, un fichier par "
        "secret, le compte admin, puis il démarre le service. Rien n'est écrit tant qu'un champ "
        "n'est pas valide. Cette page n'est joignable que depuis cette machine, par le lien "
        "affiché dans le terminal."),
    "setup.footer": ("Setup form, served once on the loopback",
                     "Formulaire d'installation, servi une seule fois en local"),
    "setup.forbidden": (
        "Open the link printed in the terminal: this page needs it.",
        "Ouvrez le lien affiché dans le terminal : cette page en a besoin."),
    "setup.fix": ("{count} field(s) to correct, marked below.",
                  "{count} champ(s) à corriger, signalés ci-dessous."),
    "setup.existing": (
        "An installation is already here ({items}): it will be moved into a backup-<time> "
        "folder, nothing is deleted.",
        "Une installation existe déjà ({items}) : elle sera déplacée dans un dossier "
        "backup-<heure>, rien n'est supprimé."),
    "setup.network": ("Network to map", "Réseau à cartographier"),
    "setup.allowed": ("Allowed ranges", "Plages autorisées"),
    "setup.allowed_help": (
        "Nothing outside these ranges is ever queried. Example: 192.0.2.0/24, 198.51.100.0/24",
        "Rien en dehors de ces plages n'est jamais interrogé. Exemple : 192.0.2.0/24, "
        "198.51.100.0/24"),
    "setup.seeds": ("Starting points", "Points de départ"),
    "setup.seeds_help": (
        "One or more switches or routers to start from (core switch, gateway); the neighbours "
        "they announce are found from there.",
        "Un ou plusieurs switchs ou routeurs par lesquels commencer (cœur de réseau, "
        "passerelle) ; les voisins qu'ils annoncent sont trouvés à partir de là."),
    "setup.exclude": ("Excluded (optional)", "Exclus (facultatif)"),
    "setup.exclude_help": ("Addresses or ranges never queried, even inside the allowed ranges.",
                           "Adresses ou plages jamais interrogées, même dans les plages "
                           "autorisées."),
    "setup.credentials": ("SNMP credentials", "Identifiants SNMP"),
    "setup.credentials_help": (
        "Tried in this order on each device; the first that answers is remembered. Each value "
        "is written to its own file (mode 600), never into the configuration.",
        "Essayés dans cet ordre sur chaque équipement ; le premier qui répond est retenu. "
        "Chaque valeur est écrite dans son propre fichier (mode 600), jamais dans la "
        "configuration."),
    "setup.cred.legend": ("Credential {n}", "Identifiant {n}"),
    "setup.cred.name": ("Name", "Nom"),
    "setup.cred.name_help": ("A label of yours, e.g. snmp-v2 or v3-core.",
                             "Une étiquette à vous, par exemple snmp-v2 ou v3-coeur."),
    "setup.cred.version": ("Version", "Version"),
    "setup.cred.community": ("Community", "Communauté"),
    "setup.cred.community_help": ("The SNMP v2c community of the devices.",
                                  "La communauté SNMP v2c des équipements."),
    "setup.cred.username": ("User", "Utilisateur"),
    "setup.cred.username_help": ("The SNMPv3 user configured on the devices.",
                                 "L'utilisateur SNMPv3 configuré sur les équipements."),
    "setup.cred.auth": ("Authentication", "Authentification"),
    "setup.cred.auth_key": ("Authentication key", "Clé d'authentification"),
    "setup.cred.priv": ("Privacy (encryption)", "Confidentialité (chiffrement)"),
    "setup.cred.priv_key": ("Privacy key", "Clé de chiffrement"),
    "setup.cred.key_help": ("At least 8 characters.", "Au moins 8 caractères."),
    "setup.cred.none": ("none", "aucune"),
    "setup.cred.scope": ("Only for (optional)", "Seulement pour (facultatif)"),
    "setup.cred.scope_help": (
        "Ranges this credential is limited to; empty: every allowed range.",
        "Plages auxquelles cet identifiant est limité ; vide : toutes les plages autorisées."),
    "setup.cred.add": ("Add another credential", "Ajouter un autre identifiant"),
    "setup.account": ("Administrator account", "Compte administrateur"),
    "setup.admin": ("Name", "Nom"),
    "setup.admin_help": ("Letters, digits, . _ @ -", "Lettres, chiffres, . _ @ -"),
    "setup.password": ("Password", "Mot de passe"),
    "setup.password_help": (
        "At least 12 characters. Stored as a hash only; it never appears in a log.",
        "Au moins 12 caractères. Seule une empreinte est stockée ; il n'apparaît dans aucun "
        "journal."),
    "setup.password2": ("Password again", "Mot de passe, encore"),
    "setup.password2_help": ("The same, to catch a typo.", "Le même, pour éviter une faute de "
                             "frappe."),
    "setup.schedule": ("Schedule", "Planification"),
    "setup.collect": ("Collect", "Collecte"),
    "setup.collect_help": (
        "Often enough to catch short-lived ARP entries; less often on a small VM.",
        "Assez souvent pour voir les entrées ARP de courte durée ; moins souvent sur une petite "
        "VM."),
    "setup.every": ("every {minutes} min", "toutes les {minutes} min"),
    "setup.export": ("Export hours", "Heures d'export"),
    "setup.export_help": ("Hours of the day the files are written, e.g. 11,18.",
                          "Heures de la journée où les fichiers sont écrits, par exemple 11,18."),
    "setup.timezone": ("Time zone", "Fuseau horaire"),
    "setup.timezone_help": ("e.g. Europe/Brussels; the files themselves stay in UTC.",
                            "Par exemple Europe/Brussels ; les fichiers eux-mêmes restent en "
                            "UTC."),
    "setup.later": (
        "All of this can be turned on or off later, on the Features page.",
        "Tout ceci s'active ou se désactive ensuite, sur la page Fonctionnalités."),
    "setup.services": ("Service scan", "Scan de services"),
    "setup.services_off": ("off", "désactivé"),
    "setup.services_on": ("every night at 02:00", "chaque nuit à 02:00"),
    "setup.services_help": (
        "Finds the services the hosts run (web, databases, printers, cameras…) by connecting to "
        "their ports: an IDS may notice it. Only the addresses already known, at a limited rate.",
        "Trouve les services des hôtes (web, bases de données, imprimantes, caméras…) en se "
        "connectant à leurs ports : un IDS peut le remarquer. Seulement les adresses déjà "
        "connues, à débit limité."),
    "setup.access": ("Access to the interface", "Accès à l'interface"),
    "setup.https_port": ("HTTPS port", "Port HTTPS"),
    "setup.https_port_help": ("The address people open: https://<this host>:<port>.",
                              "L'adresse que l'on ouvre : https://<cet hôte>:<port>."),
    "setup.http_port": ("HTTP port", "Port HTTP"),
    "setup.http_port_help": ("Plain HTTP, redirected to HTTPS only.",
                             "HTTP en clair, seulement redirigé vers HTTPS."),
    "setup.bind": ("Reachable from", "Joignable depuis"),
    "setup.bind_all": ("the network", "le réseau"),
    "setup.bind_local": ("this machine only", "cette machine seulement"),
    "setup.tls_hosts": ("Certificate names", "Noms du certificat"),
    "setup.tls_hosts_help": (
        "The names and addresses people type in their browser; the self-signed certificate "
        "is made for them.",
        "Les noms et adresses que l'on tape dans le navigateur ; le certificat auto-signé est "
        "fait pour eux."),
    "setup.submit": ("Install", "Installer"),
    "setup.done_title": ("Installed", "Installé"),
    "setup.done": ("The configuration is written.", "La configuration est écrite."),
    "setup.done_server": (
        "Go back to the terminal: the installer starts the service and prints its address. "
        "You can close this page.",
        "Retournez au terminal : l'installeur démarre le service et affiche son adresse. Vous "
        "pouvez fermer cette page."),
    "setup.done_portable": (
        "The portable interface starts now; go back to the terminal for its address.",
        "L'interface portable démarre maintenant ; retournez au terminal pour son adresse."),
    "setup.written": ("Files written", "Fichiers écrits"),
    "setup.err.required": ("Required.", "Obligatoire."),
    "setup.err.network": ("'{item}' is not a range such as 192.0.2.0/24.",
                          "« {item} » n'est pas une plage comme 192.0.2.0/24."),
    "setup.err.address": ("'{item}' is not an address or a host name.",
                          "« {item} » n'est ni une adresse ni un nom d'hôte."),
    "setup.err.seed_outside": ("{item} is outside the allowed ranges: it would never be queried.",
                               "{item} est hors des plages autorisées : il ne serait jamais "
                               "interrogé."),
    "setup.err.one_credential": ("At least one credential is needed.",
                                 "Il faut au moins un identifiant."),
    "setup.err.cred_name": ("1 to 32 letters, digits, . _ -", "1 à 32 lettres, chiffres, . _ -"),
    "setup.err.duplicate": ("Two credentials have this name.", "Deux identifiants ont ce nom."),
    "setup.err.v3_key": ("SNMPv3 keys have at least 8 characters.",
                         "Les clés SNMPv3 font au moins 8 caractères."),
    "setup.err.priv_without_auth": ("Privacy needs authentication.",
                                    "Le chiffrement demande l'authentification."),
    "setup.err.account": ("Letters, digits, . _ @ - (64 at most).",
                          "Lettres, chiffres, . _ @ - (64 au plus)."),
    "setup.err.short": ("At least {min} characters.", "Au moins {min} caractères."),
    "setup.err.mismatch": ("The two passwords differ.", "Les deux mots de passe diffèrent."),
    "setup.err.same_as_name": ("The password cannot be the account name.",
                               "Le mot de passe ne peut pas être le nom du compte."),
    "setup.err.hours": ("Hours from 0 to 23, separated by commas.",
                        "Des heures de 0 à 23, séparées par des virgules."),
    "setup.err.port": ("A port from 1 to 65535.", "Un port de 1 à 65535."),
    "setup.err.same_port": ("Must differ from the HTTPS port.", "Doit différer du port HTTPS."),
    "setup.err.timezone": ("A zone such as Europe/Brussels or UTC.",
                           "Un fuseau comme Europe/Brussels ou UTC."),
    "svc.cat.application": ("application", "application"),
    "svc.cat.backup": ("backup", "sauvegarde"),
    "svc.cat.camera": ("camera", "caméra"),
    "svc.cat.container": ("containers", "conteneurs"),
    "svc.cat.database": ("database", "base de données"),
    "svc.cat.devops": ("development", "développement"),
    "svc.cat.dhcp": ("DHCP", "DHCP"),
    "svc.cat.directory": ("directory", "annuaire"),
    "svc.cat.dns": ("DNS", "DNS"),
    "svc.cat.file-sharing": ("file sharing", "partage de fichiers"),
    "svc.cat.home-automation": ("home automation", "domotique"),
    "svc.cat.hypervisor": ("hypervisor", "hyperviseur"),
    "svc.cat.industrial": ("industrial", "industriel"),
    "svc.cat.mail": ("mail", "messagerie"),
    "svc.cat.management": ("management", "administration"),
    "svc.cat.media": ("media", "multimédia"),
    "svc.cat.messaging": ("messaging", "files de messages"),
    "svc.cat.monitoring": ("monitoring", "supervision"),
    "svc.cat.network-device": ("network device", "équipement réseau"),
    "svc.cat.network-management": ("network management", "gestion réseau"),
    "svc.cat.power": ("power", "énergie"),
    "svc.cat.printer": ("printing", "impression"),
    "svc.cat.proxy": ("proxy", "proxy"),
    "svc.cat.remote-access": ("remote access", "accès distant"),
    "svc.cat.security": ("security", "sécurité"),
    "svc.cat.storage": ("storage", "stockage"),
    "svc.cat.system": ("system", "système"),
    "svc.cat.time": ("time", "heure"),
    "svc.cat.voip": ("telephony", "téléphonie"),
    "svc.cat.vpn": ("VPN", "VPN"),
    "svc.cat.web": ("web", "web"),
    "svc.cat.unknown": ("unidentified", "non identifié"),
    "svc.conf.certain": ("certain", "certain"),
    "svc.conf.high": ("high", "élevée"),
    "svc.conf.medium": ("medium", "moyenne"),
    "svc.conf.low": ("low", "faible"),
    "svc.conf.none": ("none", "aucune"),
    "svc.view.current": ("Seen lately ({count})", "Vus récemment ({count})"),
    "svc.view.named": ("Identified ({count})", "Identifiés ({count})"),
    "svc.view.unclaimed": ("Not identified ({count})", "Non identifiés ({count})"),
    "svc.view.gone": ("Gone ({count})", "Disparus ({count})"),
    "svc.off": (
        "The service scan is off. Scan now, or choose when it runs in the scan settings, to find "
        "the services the hosts run; only the allowed ranges are scanned.",
        "Le scan de services est désactivé. Lancez-le maintenant, ou choisissez quand il tourne "
        "dans les réglages du scan, pour trouver les services des hôtes ; seules les plages "
        "autorisées sont scannées."),
    "svc.none": ("No service here.", "Aucun service ici."),
    "svc.gone": ("not seen lately", "pas vu récemment"),
    "svc.bad_label": ("This service cannot be labelled.", "Ce service ne peut pas être étiqueté."),
    "svc.category_note": ("Only the category {category}: open the Services tab again for all.",
                          "Seulement la catégorie {category} : rouvrez l'onglet Services pour "
                          "tout voir."),
    "web.tab.services": ("Services", "Services"),
    "web.application.title": ("Application", "Application"),
    "col.host": ("HOST", "HÔTE"),
    "col.category": ("CATEGORY", "CATÉGORIE"),
    "col.confidence": ("CONFIDENCE", "CONFIANCE"),
    "col.application": ("APPLICATION", "APPLICATION"),
    "col.first_seen": ("FIRST SEEN", "VU D'ABORD"),
    "hint.services.ip": ("The address the port answered on.", "L'adresse sur laquelle le port a "
                         "répondu."),
    "hint.services.host": ("The device name, or the host name the Nodes table elects; it "
                           "opens the node.", "Le nom de l'équipement, ou le nom d'hôte élu "
                           "dans le tableau Nœuds ; il ouvre le nœud."),
    "hint.services.port": ("The open port and its protocol.", "Le port ouvert et son protocole."),
    "hint.services.service": (
        "What the rules call it; hover for why. Grey: open, but no rule names it.",
        "Ce que les règles en disent ; survolez pour savoir pourquoi. En gris : ouvert, mais "
        "aucune règle ne le nomme."),
    "hint.services.category": ("The kind of service; it filters the table.",
                               "Le type de service ; il filtre le tableau."),
    "hint.services.confidence": (
        "certain: the port answered in its own protocol or named its product; high: the page "
        "title or Server header; medium: the MAC vendor and a usual port; low: the port number "
        "only.",
        "certain : le port a répondu dans son protocole ou a donné son produit ; élevée : le "
        "titre de la page ou l'en-tête Server ; moyenne : le constructeur de la MAC et un port "
        "habituel ; faible : le numéro de port seulement."),
    "hint.services.product": ("What the port said about itself (nmap -sV).",
                              "Ce que le port a dit de lui-même (nmap -sV)."),
    "hint.services.application": (
        "Which application it belongs to, written by you: kept across scans, exported in "
        "services.csv.",
        "À quelle application il appartient, écrit par vous : gardé d'un scan à l'autre, "
        "exporté dans services.csv."),
    "hint.services.first_seen": ("When a scan first found it open.",
                                 "Quand un scan l'a trouvé ouvert la première fois."),
    "hint.services.seen": ("When a scan last found it open; older than services.stale_after: "
                           "gone.", "Quand un scan l'a trouvé ouvert la dernière fois ; plus "
                           "ancien que services.stale_after : disparu."),
    "report.title": ("Network summary", "Synthèse du réseau"),
    "report.generated": ("Made on {when} ({zone})", "Établie le {when} ({zone})"),
    "report.overview": ("Overview", "Vue d'ensemble"),
    "report.devices": ("devices answering", "équipements qui répondent"),
    "report.nodes": ("nodes (MAC addresses)", "nœuds (adresses MAC)"),
    "report.links": ("physical links", "liens physiques"),
    "report.services": ("services identified", "services identifiés"),
    "report.unclaimed": ("open ports not identified", "ports ouverts non identifiés"),
    "report.unreachable": ("unreachable or not polled", "injoignables ou non interrogés"),
    "report.topology_note": (
        "From the LLDP/CDP neighbours the devices announce; dashed: announced but not polled.",
        "D'après les voisins LLDP/CDP annoncés par les équipements ; en pointillés : annoncé "
        "mais non interrogé."),
    "report.by_category": ("By category", "Par catégorie"),
    "report.applications": ("Applications", "Applications"),
    "report.dependencies": ("Dependencies", "Dépendances"),
    "report.dep_path": ("request path", "chaîne de requêtes"),
    "report.dep_hub": ("shared service", "service partagé"),
    "report.by_vendor": ("Most common vendors", "Constructeurs les plus présents"),
    "report.all_nodes": ("Every node", "Tous les nœuds"),
    "report.footer": (
        "Made by snowth_my_net from what the devices answered over SNMP and, when the service "
        "scan is on, from a port scan. Read-only: nothing was changed on any device.",
        "Établie par snowth_my_net à partir de ce que les équipements ont répondu en SNMP et, "
        "quand le scan de services est activé, d'un scan de ports. En lecture seule : rien n'a "
        "été modifié sur aucun équipement."),
    "web.files.report": ("Network summary (HTML)", "Synthèse du réseau (HTML)"),
    "svc.state.on": ("Service scan:", "Scan de services :"),
    "svc.state.off": ("Service scan: off — nothing is scanned until you choose when.",
                      "Scan de services : désactivé — rien n'est scanné tant que vous ne "
                      "choisissez pas quand."),
    "svc.when.daily": ("every day at {at}", "chaque jour à {at}"),
    "svc.when.weekly": ("every {day} at {at}", "chaque {day} à {at}"),
    "svc.state.next": ("next: {when}", "prochain : {when}"),
    "svc.state.last": (
        "last: {when}, {status}, {up} of {scanned} address(es) answered, {named} service(s)",
        "dernier : {when}, {status}, {up} adresse(s) sur {scanned} ont répondu, "
        "{named} service(s)"),
    "svc.left.unclaimed": ("{n} open port(s) not identified",
                           "{n} port(s) ouvert(s) non identifié(s)"),
    "svc.left.silent": ("{n} silent", "{n} muette(s)"),
    "svc.left.suspect": ("{n} set aside (a firewall seems to answer for them)",
                         "{n} écartée(s) (un pare-feu semble répondre à leur place)"),
    "svc.left.outside": ("{n} not scanned (outside the allowed ranges)",
                         "{n} non scannée(s) (hors des plages autorisées)"),
    "svc.left.remaining": ("{n} left for the next run", "{n} restante(s) pour le prochain passage"),
    "svc.state.running": ("running for {seconds} s…", "en cours depuis {seconds} s…"),
    "svc.run_now": ("Scan now", "Lancer maintenant"),
    "svc.settings": ("Scan settings", "Réglages du scan"),
    "svc.when": ("When", "Quand"),
    "svc.weekday": ("Day", "Jour"),
    "svc.at": ("at", "à"),
    "svc.every.off": ("never (by hand only)", "jamais (à la main seulement)"),
    "svc.every.daily": ("every day", "chaque jour"),
    "svc.every.weekly": ("every week", "chaque semaine"),
    "svc.day.mon": ("Monday", "lundi"),
    "svc.day.tue": ("Tuesday", "mardi"),
    "svc.day.wed": ("Wednesday", "mercredi"),
    "svc.day.thu": ("Thursday", "jeudi"),
    "svc.day.fri": ("Friday", "vendredi"),
    "svc.day.sat": ("Saturday", "samedi"),
    "svc.day.sun": ("Sunday", "dimanche"),
    "svc.intensity": ("Intensity", "Intensité"),
    "svc.intensity.discreet": ("discreet", "discret"),
    "svc.intensity.normal": ("normal", "normal"),
    "svc.intensity.thorough": ("thorough", "complet"),
    "svc.intensity.custom": ("as configured", "selon la configuration"),
    "svc.does.discreet": (
        "The 100 most common ports of the addresses already known and those of the services "
        "described here, 50 connections a second, no version asked.",
        "Les 100 ports les plus courants des adresses déjà connues et ceux des services décrits "
        "ici, 50 connexions par seconde, sans demander les versions."),
    "svc.does.normal": (
        "The 1000 most common ports of every address already known, 500 connections a second, "
        "versions and web page titles read.",
        "Les 1000 ports les plus courants de chaque adresse déjà connue, 500 connexions par "
        "seconde, versions et titres des pages web lus."),
    "svc.does.thorough": (
        "Every address of the allowed ranges, 1000 ports each, 1000 a second, versions "
        "and titles: finds hosts nothing else saw.",
        "Chaque adresse des plages autorisées, 1000 ports chacune, 1000 par seconde, "
        "versions et titres : trouve des hôtes que rien d'autre n'a vus."),
    "svc.guess": ("{addresses} address(es) · ≈ {connections} connections · ≈ {duration}",
                  "{addresses} adresse(s) · ≈ {connections} connexions · ≈ {duration}"),
    "svc.guess_none": ("no address to scan: none is in the allowed ranges",
                       "aucune adresse à scanner : aucune n'est dans les plages autorisées"),
    "svc.risk.discreet": (
        "Low noise: looks like ordinary traffic to most firewalls; names fewer services.",
        "Peu de bruit : ressemble à du trafic ordinaire pour la plupart des pare-feu ; nomme "
        "moins de services."),
    "svc.risk.normal": (
        "Visible: an IDS or a firewall with scan detection will probably raise an alert, once a "
        "run. Usual for an audit.",
        "Visible : un IDS ou un pare-feu qui détecte les scans lèvera probablement une alerte, "
        "une fois par passage. Habituel pour un audit."),
    "svc.risk.thorough": (
        "Noisy: an IPS may block this host for a while; a wide range fills the firewall's "
        "session table. Warn the network's owner first.",
        "Bruyant : un IPS peut bloquer cet hôte un moment ; une grande plage remplit la table de "
        "sessions du pare-feu. Prévenez d'abord le responsable du réseau."),
    "svc.custom": (
        "The configuration file sets values of its own (services.profile, rate, targets): "
        "choosing an intensity here replaces them.",
        "Le fichier de configuration fixe ses propres valeurs (services.profile, rate, "
        "targets) : choisir une intensité ici les remplace."),
    "svc.before": ("Before turning it on", "Avant de l'activer"),
    "svc.warn.ids": (
        "Tell whoever watches this network (SOC, managed firewall): a port scan is what an "
        "intrusion looks like at first.",
        "Prévenez qui surveille ce réseau (SOC, pare-feu infogéré) : un scan de ports est ce à "
        "quoi ressemble le début d'une intrusion."),
    "svc.warn.fragile": (
        "Old devices and industrial controllers (PLCs, building automation) can hang on many "
        "connections: put their ranges in discovery.exclude. Printer ports are not asked for "
        "their version, so nothing gets printed.",
        "Les équipements anciens et les automates industriels (GTB, automates) peuvent se "
        "bloquer sous beaucoup de connexions : mettez leurs plages dans discovery.exclude. Les "
        "ports d'impression ne sont pas interrogés sur leur version : rien n'est imprimé."),
    "svc.warn.where": (
        "Only addresses inside discovery.allowed are scanned, never what discovery.exclude "
        "lists; a run stops after services.max_duration and goes on the next time.",
        "Seules les adresses de discovery.allowed sont scannées, jamais celles de "
        "discovery.exclude ; un passage s'arrête après services.max_duration et reprend la "
        "fois suivante."),
    "svc.save": ("Save", "Enregistrer"),
    "svc.reset": ("back to the configuration file", "revenir au fichier de configuration"),
    "svc.bad_settings": ("These settings cannot be saved.",
                         "Ces réglages ne peuvent pas être enregistrés."),
    "job.services": ("{scanned} address(es) scanned, {named} service(s), {unclaimed} unclaimed, "
                     "{remaining} left", "{scanned} adresse(s) scannée(s), {named} service(s), "
                     "{unclaimed} non identifié(s), {remaining} restante(s)"),
    "web.do.services": ("service scan", "scan de services"),
    "web.do.integrations": ("integrations", "intégrations"),
    "web.tab.workloads": ("Containers & VMs", "Conteneurs et VM"),
    "col.state": ("STATE", "ÉTAT"),
    "wl.col.host": ("RUNS ON", "TOURNE SUR"),
    "wl.col.ports": ("PORTS", "PORTS"),
    "wl.col.image": ("IMAGE / SYSTEM", "IMAGE / SYSTÈME"),
    "wl.col.stack": ("STACK / POOL", "PILE / POOL"),
    "wl.col.source": ("FROM", "SOURCE"),
    "wl.kind.container": ("container", "conteneur"),
    "wl.kind.vm": ("VM", "VM"),
    "wl.kind.lxc": ("LXC", "LXC"),
    "wl.kind.node": ("host", "hôte"),
    "wl.state.running": ("running", "en marche"),
    "wl.state.exited": ("stopped", "arrêté"),
    "wl.state.stopped": ("stopped", "arrêté"),
    "wl.state.paused": ("paused", "en pause"),
    "wl.state.online": ("online", "en ligne"),
    "wl.state.offline": ("offline", "hors ligne"),
    "wl.view.all": ("Everything ({count})", "Tout ({count})"),
    "wl.view.container": ("Containers ({count})", "Conteneurs ({count})"),
    "wl.view.vm": ("VMs ({count})", "VM ({count})"),
    "wl.view.lxc": ("LXC ({count})", "LXC ({count})"),
    "wl.view.node": ("Hosts ({count})", "Hôtes ({count})"),
    "wl.unread": ("Nothing read yet from the integrations.",
                  "Rien de lu pour l'instant dans les intégrations."),
    "wl.none": (
        "Nothing yet: add an integration (Docker, Podman, Proxmox VE) above, or under "
        "integrations: in the configuration.",
        "Rien pour l'instant : ajoutez une intégration (Docker, Podman, Proxmox VE) ci-dessus, "
        "ou sous integrations: dans la configuration."),
    "feat.title": ("Features", "Fonctionnalités"),
    "feat.intro": (
        "Every switch in one place. What you set here applies from the next collect, export or "
        "scan, without a restart, and wins over the configuration file.",
        "Tous les interrupteurs au même endroit. Ce que vous réglez ici s'applique dès la "
        "prochaine collecte, export ou scan, sans redémarrage, et prime sur le fichier de "
        "configuration."),
    "feat.on": ("on", "activé"),
    "feat.off": ("off", "désactivé"),
    "feat.here": ("set here", "réglé ici"),
    "feat.see": ("See", "Voir"),
    "feat.group.auto": ("What runs by itself", "Ce qui tourne tout seul"),
    "feat.group.find": ("How the network is explored", "Comment le réseau est exploré"),
    "feat.group.scan": ("Services, containers and ports", "Services, conteneurs et ports"),
    "feat.collect": ("Automatic collect", "Collecte automatique"),
    "feat.does.collect": (
        "Reads the devices over SNMP on schedule. Off, the Collect button still works.",
        "Lit les équipements en SNMP selon l'horaire. Désactivée, le bouton Collecte marche "
        "toujours."),
    "feat.export": ("Automatic export", "Export automatique"),
    "feat.does.export": (
        "Writes the files (CSV, map, summary) on schedule. Off, the Export button still works.",
        "Écrit les fichiers (CSV, carte, synthèse) selon l'horaire. Désactivé, le bouton Export "
        "marche toujours."),
    "feat.push": ("Push to other tools", "Envoi vers d'autres outils"),
    "feat.does.push": (
        "Sends the exported files to the targets of the configuration. Off, nothing leaves, not "
        "even with the button.",
        "Envoie les fichiers exportés aux destinations de la configuration. Désactivé, rien ne "
        "part, même avec le bouton."),
    "feat.follow": ("Follow the neighbours", "Suivre les voisins"),
    "feat.does.follow": (
        "A device announced over LLDP or CDP is asked too, inside the allowed ranges.",
        "Un équipement annoncé en LLDP ou CDP est interrogé aussi, dans les plages autorisées."),
    "feat.dns": ("Names from the DNS", "Noms par le DNS"),
    "feat.does.dns": ("Asks the DNS server for the name of each address, at export.",
                      "Demande au serveur DNS le nom de chaque adresse, à l'export."),
    "feat.names": ("Ask the hosts their name", "Demander leur nom aux hôtes"),
    "feat.does.names": (
        "NetBIOS, LLMNR and mDNS: one packet per address and protocol. An intrusion detection "
        "system may notice it.",
        "NetBIOS, LLMNR et mDNS : un paquet par adresse et par protocole. Un système de détection "
        "d'intrusion peut le remarquer."),
    "feat.services": ("Service scan", "Scan de services"),
    "feat.does.services": (
        "Connects to the ports of the known hosts, every night, to say what they run. An "
        "intrusion detection system may notice it.",
        "Se connecte chaque nuit aux ports des hôtes connus pour dire ce qu'ils font tourner. Un "
        "système de détection d'intrusion peut le remarquer."),
    "feat.port_scan": ("Port scan of one address", "Scan de ports d'une adresse"),
    "feat.does.port_scan": (
        "The IP of a device opens a page where an admin starts a scan of that address alone.",
        "L'IP d'un équipement ouvre une page où un admin lance un scan de cette seule adresse."),
    "feat.integrations": ("Docker, Podman, Proxmox", "Docker, Podman, Proxmox"),
    "feat.does.integrations": (
        "Lists the containers and virtual machines; each server is turned on by itself.",
        "Liste les conteneurs et les machines virtuelles ; chaque serveur s'active séparément."),
    "feat.integrations_state": ("{on} on, of {count}", "{on} active(s) sur {count}"),
    "feat.missing.collect": ("no schedule in the configuration",
                             "aucun horaire dans la configuration"),
    "feat.missing.export": ("no schedule in the configuration",
                            "aucun horaire dans la configuration"),
    "feat.missing.push": ("no target in the configuration",
                          "aucune destination dans la configuration"),
    "feat.missing.nmap": ("nmap is not installed on this machine",
                          "nmap n'est pas installé sur cette machine"),
    "feat.ranges": ("Where the tool may go", "Où l'outil a le droit d'aller"),
    "feat.allowed": ("Allowed ranges, one per line", "Plages autorisées, une par ligne"),
    "feat.does.allowed": (
        "Neighbours, scans and addresses added by hand stay inside these ranges; the excluded "
        "ones of the configuration stay excluded. An SNMP secret keeps to the ranges it was typed "
        "for: to use it on a new one, type it again.",
        "Les voisins suivis, les scans et les adresses ajoutées à la main restent dans ces plages ;"
        " celles que la configuration exclut restent exclues. Un secret SNMP reste limité aux "
        "plages pour lesquelles il a été saisi : pour l'utiliser sur une nouvelle, retapez-le."),
    "feat.to_snmp": ("SNMP credentials", "Accès SNMP"),
    "feat.save": ("Save", "Enregistrer"),
    "feat.waiting": (
        "To read the new ranges, type the secret again on the SNMP page for: {names}.",
        "Pour lire les nouvelles plages, retapez le secret sur la page SNMP pour : {names}."),
    "feat.reset": ("Back to the configuration file", "Revenir au fichier de configuration"),
    "feat.reset_confirm": ("Forget everything set on this page?",
                           "Oublier tout ce qui est réglé sur cette page ?"),
    "feat.done.on": ("{name}: on.", "{name} : activé."),
    "feat.done.off": ("{name}: off.", "{name} : désactivé."),
    "feat.done.reset": ("The configuration file decides again.",
                        "Le fichier de configuration décide à nouveau."),
    "feat.done.allowed": ("{count} allowed range(s) saved.",
                          "{count} plage(s) autorisée(s) enregistrée(s)."),
    "feat.err.unknown": ("This cannot be switched here.", "Ceci ne se règle pas ici."),
    "feat.err.ranges": ("Set the allowed ranges first, below.",
                        "Réglez d'abord les plages autorisées, plus bas."),
    "feat.err.empty": ("Give at least one range.", "Donnez au moins une plage."),
    "feat.err.many": ("{max} ranges at most.", "{max} plages au maximum."),
    "feat.err.network": ("{item} is not a range (example: 192.0.2.0/24).",
                         "{item} n'est pas une plage (exemple : 192.0.2.0/24)."),
    "feat.err.wide": ("{item} is too wide: /{widest} at most here.",
                      "{item} est trop large : /{widest} au maximum ici."),
    "upd.version": ("Version {version}.", "Version {version}."),
    "upd.server": ("To update, on the server, in the folder of snowth_my_net:",
                   "Pour mettre à jour, sur le serveur, dans le dossier de snowth_my_net :"),
    "upd.check": ("Look for an update", "Chercher une mise à jour"),
    "upd.install": ("Install version {version}", "Installer la version {version}"),
    "upd.rollback": ("Back to version {version}", "Revenir à la version {version}"),
    "upd.latest": ("Version {version} is the latest one.", "La version {version} est la dernière."),
    "upd.found": ("Version {version}, of {date}, is available: its signature is right.",
                  "La version {version}, du {date}, est disponible : sa signature est bonne."),
    "upd.done": ("Version {version} is in place.", "La version {version} est en place."),
    "upd.restart": ("Close this page and start snowth-portable again. The missions are untouched.",
                    "Fermez cette page et relancez snowth-portable. Les missions sont intactes."),
    "upd.err.nokey": ("This copy holds no update key: replace its folder by hand.",
                      "Cette copie ne contient pas de clé de mise à jour : remplacez son dossier à "
                      "la main."),
    "upd.err.signature": (
        "The signature is not right: nothing was installed. Do not use these files.",
        "La signature n'est pas bonne : rien n'a été installé. N'utilisez pas ces fichiers."),
    "upd.err.bad": ("The release is damaged ({reason}): nothing was installed.",
                    "La version est abîmée ({reason}) : rien n'a été installé."),
    "upd.err.network": ("The release cannot be fetched ({reason}).",
                        "La version ne peut pas être téléchargée ({reason})."),
    "upd.err.none": ("No release is published there ({reason}).",
                     "Aucune version n'y est publiée ({reason})."),
    "upd.err.file": ("{name} is missing in {folder}.", "{name} manque dans {folder}."),
    "upd.err.old": ("Version {version} is not newer than {current}: nothing to install.",
                    "La version {version} n'est pas plus récente que {current} : rien à "
                    "installer."),
    "upd.err.clone": ("This folder is a git clone: update it with git.",
                      "Ce dossier est un clone git : mettez-le à jour avec git."),
    "upd.err.unfinished": ("An update was cut short: start snowth again, it puts things right.",
                           "Une mise à jour a été interrompue : relancez snowth, il remet tout en "
                           "ordre."),
    "upd.err.nothing": ("No version is prepared.", "Aucune version n'est préparée."),
    "upd.err.noprevious": ("There is no previous version.", "Il n'y a pas de version précédente."),
    "upd.err.busy": ("A file is in use ({reason}): the version in place was kept.",
                     "Un fichier est utilisé ({reason}) : la version en place est gardée."),
    "wl.integrations": ("Integrations", "Intégrations"),
    "wl.manage": ("Manage the integrations (password again)",
                  "Gérer les intégrations (mot de passe redemandé)"),
    "wl.int.empty": ("No integration yet.", "Aucune intégration pour l'instant."),
    "wl.int.kind.docker": ("Docker / Podman", "Docker / Podman"),
    "wl.int.kind.proxmox": ("Proxmox VE", "Proxmox VE"),
    "wl.int.on": ("on", "activée"),
    "wl.int.off": ("off", "désactivée"),
    "wl.int.origin.configuration": ("from the configuration", "depuis la configuration"),
    "wl.int.origin.interface": ("added here", "ajoutée ici"),
    "wl.int.insecure": ("certificate NOT verified", "certificat NON vérifié"),
    "wl.int.read": ("read {when}: {count} item(s)", "lue le {when} : {count} élément(s)"),
    "wl.int.failed": ("last read failed: {error}", "dernière lecture en échec : {error}"),
    "wl.int.never": ("not read yet (each collect reads it)",
                     "pas encore lue (chaque collecte la lit)"),
    "wl.int.read_now": ("Read now", "Lire maintenant"),
    "wl.int.switch_off": ("Turn off", "Désactiver"),
    "wl.int.switch_on": ("Turn on", "Activer"),
    "wl.int.remove": ("Remove", "Supprimer"),
    "wl.int.remove_confirm": ("Remove the integration {name} and its token?",
                              "Supprimer l'intégration {name} et son jeton ?"),
    "wl.add.title": ("Add an integration", "Ajouter une intégration"),
    "wl.add.kind": ("Kind", "Type"),
    "wl.add.url": ("Address", "Adresse"),
    "wl.add.url_help": (
        "Proxmox VE: https://host:8006. Docker: unix:///var/run/docker.sock through a "
        "read-only socket proxy (http://socket-proxy:2375), or https://host:2376.",
        "Proxmox VE : https://hôte:8006. Docker : unix:///var/run/docker.sock via un proxy de "
        "socket en lecture seule (http://socket-proxy:2375), ou https://hôte:2376."),
    "wl.add.next": ("Next", "Suivant"),
    "wl.add.cert_intro": (
        "The server presents this certificate. Compare its fingerprint with the server's own "
        "before trusting it:",
        "Le serveur présente ce certificat. Comparez son empreinte avec celle du serveur "
        "lui-même avant de lui faire confiance :"),
    "wl.add.fingerprint": ("SHA-256 fingerprint", "Empreinte SHA-256"),
    "wl.add.subject": ("Issued to", "Délivré à"),
    "wl.add.until": ("Valid until", "Valable jusqu'au"),
    "wl.add.compare_proxmox": (
        "On the node: System → Certificates → pve-ssl.pem, or openssl x509 -in "
        "/etc/pve/local/pve-ssl.pem -noout -fingerprint -sha256",
        "Sur le nœud : System → Certificates → pve-ssl.pem, ou openssl x509 -in "
        "/etc/pve/local/pve-ssl.pem -noout -fingerprint -sha256"),
    "wl.add.compare_docker": (
        "On the Docker host: openssl x509 -in <the engine's certificate> -noout -fingerprint "
        "-sha256",
        "Sur l'hôte Docker : openssl x509 -in <le certificat du moteur> -noout -fingerprint "
        "-sha256"),
    "wl.add.trust": ("Trust", "Confiance"),
    "wl.add.trust_pin": ("Trust this certificate, and only it (recommended for a self-signed one)",
                         "Faire confiance à ce certificat, et à lui seul (recommandé s'il est "
                         "auto-signé)"),
    "wl.add.trust_system": ("Signed by a known authority: check it as a browser would",
                            "Signé par une autorité connue : le vérifier comme un navigateur"),
    "wl.add.trust_none": (
        "Do not check the certificate (not recommended: whoever sits in the path can read the "
        "token)",
        "Ne pas vérifier le certificat (déconseillé : qui se trouve sur le chemin peut lire le "
        "jeton)"),
    "wl.add.name": ("Name", "Nom"),
    "wl.add.token": ("API token", "Jeton API"),
    "wl.add.token_help": (
        "user@realm!id=secret, with the PVEAuditor role. Kept in the state directory (mode 600), "
        "never shown again.",
        "utilisateur@realm!id=secret, avec le rôle PVEAuditor. Gardé dans le répertoire d'état "
        "(mode 600), jamais réaffiché."),
    "wl.add.host_address": ("Host address", "Adresse de l'hôte"),
    "wl.add.docker_help": (
        "Where the published ports answer, to tie them to the host. The Docker socket is root "
        "on that host: give snowth a read-only proxy of it, never the socket itself.",
        "Où répondent les ports publiés, pour les rattacher à l'hôte. Le socket Docker vaut "
        "root sur cet hôte : donnez à snowth un proxy en lecture seule, jamais le socket "
        "lui-même."),
    "wl.add.save": ("Add and read", "Ajouter et lire"),
    "wl.add.bad_url": ("This address cannot be used (Proxmox: https:// only).",
                       "Cette adresse n'est pas utilisable (Proxmox : https:// seulement)."),
    "wl.add.bad_trust": ("Choose how its certificate is trusted.",
                         "Choisissez comment faire confiance à son certificat."),
    "wl.add.unreachable": ("The server cannot be reached from here: {error}",
                           "Le serveur n'est pas joignable d'ici : {error}"),
    "job.integrations": ("{read} integration(s) read, {failed} failed, {workloads} item(s)",
                         "{read} intégration(s) lue(s), {failed} en échec, {workloads} "
                         "élément(s)"),
    "hint.workloads.kind": ("Container, VM, LXC, or the host that runs them.",
                            "Conteneur, VM, LXC, ou l'hôte qui les fait tourner."),
    "hint.workloads.name": ("As its system names it; hover for its id.",
                            "Tel que son système le nomme ; survolez pour son identifiant."),
    "hint.workloads.host": ("The engine or the Proxmox node it runs on.",
                            "Le moteur ou le nœud Proxmox sur lequel il tourne."),
    "hint.workloads.state": ("As its system says; not listed for two days: gone.",
                             "Selon son système ; plus listé depuis deux jours : disparu."),
    "hint.workloads.ip": ("Its addresses (the guest agent, for a VM), else its MAC.",
                          "Ses adresses (l'agent invité, pour une VM), sinon sa MAC."),
    "hint.workloads.ports": ("Published→inside/protocol for a container.",
                             "Publié→interne/protocole pour un conteneur."),
    "hint.workloads.image": ("The container image; its services are named from it.",
                             "L'image du conteneur ; ses services sont nommés d'après elle."),
    "hint.workloads.stack": ("The Compose project, or the Proxmox pool.",
                             "Le projet Compose, ou le pool Proxmox."),
    "hint.workloads.source": ("Which integration listed it.", "Quelle intégration l'a listé."),
    "hint.workloads.seen": ("When it was last listed.", "Quand il a été listé pour la dernière "
                            "fois."),
    "svc.name.http": ("Web server", "Serveur web"),
    "svc.name.https": ("Web server (TLS)", "Serveur web (TLS)"),
    "svc.name.rdp": ("Remote Desktop", "Bureau à distance"),
    "svc.name.smb": ("SMB file sharing", "Partage de fichiers SMB"),
    "svc.name.squid": ("Squid proxy", "Proxy Squid"),
    "svc.name.docker-registry": ("Container registry", "Registre de conteneurs"),
    "svc.name.iscsi": ("iSCSI target", "Cible iSCSI"),
    "svc.name.mqtt": ("MQTT broker", "Broker MQTT"),
    "svc.name.sip": ("SIP (VoIP)", "SIP (VoIP)"),
    "svc.name.ip-phone": ("IP phone", "Téléphone IP"),
    "svc.name.rtsp": ("RTSP video stream", "Flux vidéo RTSP"),
    "svc.name.camera": ("IP camera", "Caméra IP"),
    "svc.name.nvr": ("Video recorder", "Enregistreur vidéo"),
    "svc.name.ipp": ("IPP printing", "Impression IPP"),
    "svc.name.jetdirect": ("Raw printing (JetDirect)", "Impression brute (JetDirect)"),
    "svc.name.lpd": ("LPD printing", "Impression LPD"),
    "svc.name.printer": ("Printer", "Imprimante"),
    "svc.name.snmp": ("SNMP agent", "Agent SNMP"),
    "svc.name.node-exporter": ("Prometheus exporter", "Exporteur Prometheus"),
    "svc.name.unifi": ("UniFi controller", "Contrôleur UniFi"),
    "svc.name.omada": ("Omada controller", "Contrôleur Omada"),
    "svc.name.sophos": ("Sophos firewall", "Pare-feu Sophos"),
    "svc.name.paloalto": ("Palo Alto firewall", "Pare-feu Palo Alto"),
    "svc.name.cisco-web": ("Cisco device web UI", "Interface web Cisco"),
    "svc.name.aruba": ("Aruba / HPE network device", "Équipement réseau Aruba / HPE"),
    "svc.name.wifi-ap": ("Wi-Fi access point", "Borne Wi-Fi"),
    "svc.name.switch-web": ("Switch web UI", "Interface web de switch"),
    "svc.name.ups": ("UPS / PDU", "Onduleur / PDU"),
    "svc.name.rabbit-mgmt": ("Message queue console", "Console de files de messages"),
    "svc.name.upnp": ("UPnP device", "Équipement UPnP"),
    "cap.telephone": ("telephone", "téléphone"),
    "cap.station": ("station", "poste"),
    "cap.bridge": ("bridge", "switch"),
    "cap.router": ("router", "routeur"),
    "cap.wlan_ap": ("Wi-Fi access point", "borne Wi-Fi"),
    "cap.repeater": ("repeater", "répéteur"),
    "cap.docsis": ("cable modem", "modem câble"),
    "cap.other": ("other", "autre"),
    "cap.none": ("none", "aucune"),
    "portable.title": (
        "snowth_my_net portable",
        "snowth_my_net portable"),
    "portable.home": (
        "One mission, one encrypted file. Its password is asked here and nowhere kept: "
        "lost, the mission is lost.",
        "Une mission, un fichier chiffré. Son mot de passe est demandé ici et n'est gardé "
        "nulle part : perdu, la mission est perdue."),
    "portable.none": (
        "No mission yet.",
        "Aucune mission pour l'instant."),
    "portable.new": (
        "New mission",
        "Nouvelle mission"),
    "portable.open": (
        "Open",
        "Ouvrir"),
    "portable.quit": (
        "Quit",
        "Quitter"),
    "portable.bye": (
        "snowth_my_net is closed. You can close this page.",
        "snowth_my_net est fermé. Vous pouvez fermer cette page."),
    "portable.is_open": (
        "The mission {name} is open.",
        "La mission {name} est ouverte."),
    "portable.go": (
        "Go to the interface",
        "Aller à l'interface"),
    "portable.unknown": (
        "No such mission.",
        "Cette mission n'existe pas."),
    "portable.wrong": ("Wrong password, or a damaged file.",
                       "Mot de passe incorrect, ou fichier abîmé."),
    "portable.not_opened": (
        "Not opened: {reason}",
        "Non ouverte : {reason}"),
    "portable.failed": (
        "That failed: {reason}",
        "Échec : {reason}"),
    "portable.delete": (
        "Delete",
        "Supprimer"),
    "portable.delete_type": (
        "Type the name of the mission to erase it, unexported:",
        "Tapez le nom de la mission pour l'effacer sans l'exporter :"),
    "portable.delete_do": (
        "Erase",
        "Effacer"),
    "portable.delete_mismatch": (
        "The name typed is not the mission's: nothing was erased.",
        "Le nom tapé n'est pas celui de la mission : rien n'a été effacé."),
    "portable.deleted": (
        "The mission {name} is erased.",
        "La mission {name} est effacée."),
    "portable.mission": (
        "Mission",
        "Mission"),
    "portable.name": (
        "Name",
        "Nom"),
    "portable.name_help": (
        "It names the encrypted file, so anyone holding the computer can read it: prefer a "
        "code to a client's name.",
        "Il nomme le fichier chiffré : qui tient l'ordinateur peut le lire. Préférez un "
        "code au nom d'un client."),
    "portable.bad_name": (
        "Letters, digits, spaces, . _ - (48 at most), starting and ending with a letter or "
        "a digit.",
        "Lettres, chiffres, espaces, . _ - (48 au plus), avec une lettre ou un chiffre au "
        "début et à la fin."),
    "portable.exists": (
        "A mission has this name already.",
        "Une mission porte déjà ce nom."),
    "portable.password_help": (
        "At least 12 characters. It encrypts the mission; nobody can recover it.",
        "Au moins 12 caractères. Il chiffre la mission ; personne ne peut le retrouver."),
    "portable.intro": (
        "Fill this in and the first collect starts. Everything is kept in one encrypted "
        "file on this computer.",
        "Remplissez ce formulaire et la première collecte démarre. Tout est gardé dans un "
        "seul fichier chiffré sur cet ordinateur."),
    "portable.credentials_help": (
        "Tried in this order on each device; the first that answers is remembered. They are"
        " kept in the encrypted file only, never written in clear.",
        "Essayés dans cet ordre sur chaque équipement ; le premier qui répond est retenu. "
        "Ils ne sont gardés que dans le fichier chiffré, jamais écrits en clair."),
    "portable.create": (
        "Create and start",
        "Créer et démarrer"),
    "mission.tab": (
        "Mission",
        "Mission"),
    "mission.title": (
        "Mission {name}",
        "Mission {name}"),
    "mission.keep": (
        "Pause",
        "Mettre en pause"),
    "mission.keep_help": (
        "Saved in the encrypted file at {when}, and again within a minute of every change. "
        "Close it to come back later with the password.",
        "Enregistrée dans le fichier chiffré le {when}, puis de nouveau dans la minute "
        "après chaque changement. Fermez-la pour y revenir plus tard avec le mot de passe."),
    "mission.shield_ram": (
        "While it is open, its data is in memory only, not on the disk.",
        "Tant qu'elle est ouverte, ses données sont en mémoire seulement, pas sur le "
        "disque."),
    "mission.shield_efs": (
        "While it is open, its data is in a folder Windows encrypts for your account, "
        "erased when you close.",
        "Tant qu'elle est ouverte, ses données sont dans un dossier que Windows chiffre "
        "pour votre compte, effacé à la fermeture."),
    "mission.shield_disk": (
        "While it is open, its data (not the SNMP credentials typed in the form) is in "
        "clear in a temporary folder, erased when you close. Encrypt this computer's disk "
        "(BitLocker) to protect it meanwhile.",
        "Tant qu'elle est ouverte, ses données (pas les identifiants SNMP saisis dans le "
        "formulaire) sont en clair dans un dossier temporaire, effacé à la fermeture. "
        "Chiffrez le disque de cet ordinateur (BitLocker) pour les protéger entre-temps."),
    "mission.export_do": (
        "Export a zip",
        "Exporter un zip"),
    "mission.save_do": (
        "Save now",
        "Enregistrer maintenant"),
    "mission.close_do": (
        "Save and close",
        "Enregistrer et fermer"),
    "mission.finish": (
        "Finish the audit",
        "Terminer l'audit"),
    "mission.finish_help": (
        "Exports everything into one zip in the exports folder, reads it back, then erases "
        "the mission: its data, its credentials, its encrypted file. There is no way back. "
        "The zip is not encrypted: it is yours to hand over.",
        "Exporte tout dans un zip du dossier exports, le relit, puis efface la mission : "
        "ses données, ses identifiants, son fichier chiffré. C'est sans retour. Le zip "
        "n'est pas chiffré : c'est ce que vous remettez."),
    "mission.password": (
        "Mission password",
        "Mot de passe de la mission"),
    "mission.finish_do": (
        "Export, then erase everything",
        "Exporter, puis tout effacer"),
    "mission.saved": (
        "Saved.",
        "Enregistrée."),
    "mission.exported": (
        "Exported: {path}",
        "Exporté : {path}"),
    "mission.closed": (
        "The mission is saved, encrypted, and closed.",
        "La mission est enregistrée, chiffrée et fermée."),
    "mission.finished": (
        "The audit is finished: exported, and erased from this computer.",
        "L'audit est terminé : exporté, puis effacé de cet ordinateur."),
    "mission.left": (
        "Closed, but something could not be erased: {path}",
        "Fermée, mais quelque chose n'a pas pu être effacé : {path}"),
    "mission.zip": (
        "The zip to hand over:",
        "Le zip à remettre :"),
    "mission.home": (
        "Back to the missions",
        "Retour aux missions"),
    "mission.wrong": (
        "Wrong password: nothing was erased.",
        "Mot de passe incorrect : rien n'a été effacé."),
    "mission.failed": (
        "That failed, nothing was erased: {reason}",
        "Échec, rien n'a été effacé : {reason}"),
    "cred.title": (
        "SNMP credentials",
        "Identifiants SNMP"),
    "cred.help": (
        "Tried in this order on each device. What you type is kept in a private file on the"
        " server and never shown again; a change applies from the next collect, without a "
        "restart.",
        "Essayés dans cet ordre sur chaque équipement. Ce que vous tapez est gardé dans un "
        "fichier privé du serveur et n'est plus jamais affiché ; un changement s'applique "
        "dès la collecte suivante, sans redémarrage."),
    "cred.everywhere": (
        "every allowed range",
        "toutes les plages autorisées"),
    "cred.origin_configuration": (
        "from the configuration",
        "depuis la configuration"),
    "cred.origin_interface": (
        "made here",
        "créé ici"),
    "cred.origin_changed": (
        "changed here",
        "modifié ici"),
    "cred.change": (
        "Change",
        "Modifier"),
    "cred.add": (
        "Add a credential",
        "Ajouter un identifiant"),
    "cred.unchanged": (
        "unchanged if empty",
        "inchangé si vide"),
    "cred.try": (
        "collect right away",
        "collecter aussitôt"),
    "cred.save": (
        "Save",
        "Enregistrer"),
    "cred.remove": (
        "Remove",
        "Supprimer"),
    "cred.remove_confirm": (
        "Remove the credential {name}?",
        "Supprimer l'identifiant {name} ?"),
    "cred.back": (
        "Back to the configuration",
        "Revenir à la configuration"),
    "cred.back_confirm": (
        "Forget what was changed here, and use {name} as the configuration says?",
        "Oublier ce qui a été modifié ici, et reprendre {name} comme dans la configuration "
        "?"),
    "cred.saved": (
        "Credential {name} saved.",
        "Identifiant {name} enregistré."),
    "cred.removed": (
        "Credential {name}: what was set here is forgotten.",
        "Identifiant {name} : ce qui avait été réglé ici est oublié."),
    "cred.err.name": (
        "Name: 1 to 32 letters, digits, . _ - (starting with a letter or a digit).",
        "Nom : 1 à 32 lettres, chiffres, . _ - (en commençant par une lettre ou un "
        "chiffre)."),
    "cred.err.exists": (
        "A credential named {name} exists already.",
        "Un identifiant nommé {name} existe déjà."),
    "cred.err.unknown": (
        "No credential named {name} was set here.",
        "Aucun identifiant nommé {name} n'a été réglé ici."),
    "cred.err.used": (
        "{name} is chosen by name for {count} address(es): change those first.",
        "{name} est choisi pour {count} adresse(s) : changez-les d'abord."),
    "cred.err.many": (
        "{max} credentials at most.",
        "{max} identifiants au plus."),
    "cred.err.network": (
        "'{item}' is not a range such as 192.0.2.0/24.",
        "« {item} » n'est pas une plage comme 192.0.2.0/24."),
    "cred.err.scope": (
        "A range cannot be read.",
        "Une plage est illisible."),
    "cred.err.username": (
        "SNMPv3 needs a user (64 characters at most).",
        "SNMPv3 demande un utilisateur (64 caractères au plus)."),
    "cred.err.priv": (
        "Encryption needs authentication.",
        "Le chiffrement demande l'authentification."),
    "cred.err.protocol": (
        "Unknown version or protocol.",
        "Version ou protocole inconnu."),
    "cred.err.secret": (
        "A community or a key is printable text, 255 characters at most, with no space "
        "around it.",
        "Une communauté ou une clé est un texte imprimable, de 255 caractères au plus, sans"
        " espace autour."),
    "cred.err.short": (
        "SNMPv3 keys have at least 8 characters.",
        "Les clés SNMPv3 font au moins 8 caractères."),
    "cred.err.wider": ("Type the secret again to use it on more ranges than now.",
                       "Retapez le secret pour l'utiliser sur plus de plages qu'actuellement."),
    "cred.err.missing": (
        "{field}: required.",
        "{field} : obligatoire."),
    "cred.err.invalid": (
        "This credential is not complete: {reason}",
        "Cet identifiant n'est pas complet : {reason}"),
    "web.role.viewer": ("viewer", "lecteur"),
    "web.role.operator": ("operator", "opérateur"),
    "web.role.admin": ("admin", "admin"),
    "web.role.title": ("Not for your role", "Pas pour votre rôle"),
    "web.role.refused": ("Your account has the role {role}: this page needs more. Ask an "
                         "administrator to change it on the Accounts page.",
                         "Votre compte a le rôle {role} : cette page demande davantage. "
                         "Demandez à un administrateur de le changer dans la page Comptes."),
    "web.accounts.tab": ("Accounts", "Comptes"),
    "web.accounts.title": ("Web accounts", "Comptes web"),
    "web.accounts.intro": (
        "Who may sign in, and what each one may do: a viewer reads every page and file, an "
        "operator also names MACs and starts runs, an admin also manages SNMP and these "
        "accounts.",
        "Qui peut se connecter et ce que chacun peut faire : un lecteur lit toutes les pages et "
        "tous les fichiers, un opérateur nomme aussi les MAC et lance les exécutions, un admin "
        "gère aussi le SNMP et ces comptes."),
    "web.accounts.add": ("New account", "Nouveau compte"),
    "web.accounts.name_hint": ("name, e.g. alice", "nom, ex. alice"),
    "web.accounts.role": ("Role", "Rôle"),
    "web.accounts.create": ("Create", "Créer"),
    "web.accounts.add_help": (
        "A one-time password is shown once, here: give it to the person, who chooses their own "
        "at the first sign-in. Letters, digits, . _ @ - only.",
        "Un mot de passe à usage unique s'affiche une seule fois, ici : transmettez-le à la "
        "personne, qui choisit le sien à la première connexion. Lettres, chiffres, . _ @ - "
        "uniquement."),
    "web.accounts.where": ("Declared in", "Déclaré dans"),
    "web.accounts.state": ("Password", "Mot de passe"),
    "web.accounts.from_page": ("this page", "cette page"),
    "web.accounts.from_config": ("configuration", "configuration"),
    "web.accounts.from_file": ("configuration (hash file)", "configuration (fichier de hash)"),
    "web.accounts.pending": ("one-time, not used yet", "à usage unique, pas encore utilisé"),
    "web.accounts.ready": ("chosen by its owner", "choisi par son titulaire"),
    "web.accounts.no_password": ("none yet: restart the interface, or reset",
                                 "aucun : redémarrez l'interface, ou réinitialisez"),
    "web.accounts.you": ("(you)", "(vous)"),
    "web.accounts.reset": ("New password", "Nouveau mot de passe"),
    "web.accounts.reset_confirm": (
        "Give {name} a new one-time password? Their open sessions are closed.",
        "Donner à {name} un nouveau mot de passe à usage unique ? Ses sessions ouvertes sont "
        "fermées."),
    "web.accounts.remove": ("Remove", "Supprimer"),
    "web.accounts.remove_confirm": ("Remove the account {name}? Their sessions are closed.",
                                    "Supprimer le compte {name} ? Ses sessions sont fermées."),
    "web.accounts.secret": ("One-time password for {name}:",
                            "Mot de passe à usage unique de {name} :"),
    "web.accounts.secret_note": (
        "Shown this once and never stored in clear: copy it now. It works for one sign-in, "
        "where its owner must choose their own.",
        "Affiché cette fois seulement et jamais stocké en clair : copiez-le maintenant. Il sert "
        "pour une connexion, où le titulaire doit choisir le sien."),
    "web.accounts.added": ("Account {name} created with the role {role}.",
                           "Compte {name} créé avec le rôle {role}."),
    "web.accounts.reset_done": ("{name} has a new one-time password; their sessions are closed.",
                                "{name} a un nouveau mot de passe à usage unique ; ses sessions "
                                "sont fermées."),
    "web.accounts.role_saved": ("{name} now has the role {role}.",
                                "{name} a maintenant le rôle {role}."),
    "web.accounts.removed": ("Account {name} removed.", "Compte {name} supprimé."),
    "web.accounts.bad_name": (
        "'{name}' is not a usable name: 1 to 64 letters, digits, . _ @ -, starting with a letter "
        "or a digit.",
        "« {name} » n'est pas un nom utilisable : 1 à 64 lettres, chiffres, . _ @ -, commençant "
        "par une lettre ou un chiffre."),
    "web.accounts.bad_role": ("Unknown role.", "Rôle inconnu."),
    "web.accounts.exists": ("An account named {name} already exists.",
                            "Un compte nommé {name} existe déjà."),
    "web.accounts.unknown": ("No account named {name}.", "Aucun compte nommé {name}."),
    "web.accounts.not_yourself": (
        "Not on your own account: change your password from the Password link, and ask another "
        "admin for anything else.",
        "Pas sur votre propre compte : changez votre mot de passe via le lien Mot de passe, et "
        "demandez à un autre admin pour le reste."),
    "web.accounts.configured": (
        "{name} is declared in the configuration: change its role or remove it there "
        "(web.auth.users), then restart the interface.",
        "{name} est déclaré dans la configuration : changez son rôle ou supprimez-le là "
        "(web.auth.users), puis redémarrez l'interface."),
    "web.accounts.from_file_note": (
        "The password of {name} comes from a hash file of the configuration: change it there.",
        "Le mot de passe de {name} vient d'un fichier de hash de la configuration : changez-le "
        "là."),
    "web.accounts.config_note": (
        "Accounts declared in the configuration (web.auth.users) keep the role written there. "
        "Accounts made on this page live in web_accounts.json, next to the state; they work "
        "only while the configuration declares at least one account.",
        "Les comptes déclarés dans la configuration (web.auth.users) gardent le rôle qui y est "
        "écrit. Les comptes créés sur cette page vivent dans web_accounts.json, à côté de "
        "l'état ; ils ne fonctionnent que tant que la configuration déclare au moins un compte."),
    "web.how": ("How to read this table", "Comment lire ce tableau"),
    "web.columns": ("Columns", "Colonnes"),
    "web.columns.reset": ("Reset the widths", "Réinitialiser les largeurs"),
    "web.disagree": ("{count} row(s): the names given by hand, by DNS and by the host itself "
                     "do not all agree. One of them is wrong, and which one is not for this "
                     "tool to decide.",
                     "{count} ligne(s) : les noms donnés à la main, par le DNS et par la "
                     "machine elle-même ne concordent pas tous. L'un d'eux est faux, et ce "
                     "n'est pas à cet outil de dire lequel."),
    "web.disagree.show": ("Show only those", "N'afficher que celles-là"),
    "web.disagree.all": ("Show every row", "Afficher toutes les lignes"),
    "web.view.live": ("Seen at the last collect ({count})",
                      "Vues à la dernière collecte ({count})"),
    "web.view.all": ("Everything, history included ({count})",
                     "Tout, historique compris ({count})"),
    "web.view.norandom": ("Without local MACs ({count})", "Sans MAC locaux ({count})"),
    "web.view.random": ("Local MACs only ({count})", "MAC locaux seulement ({count})"),
    "web.view.churn": ("Address changes often ({count})", "Change souvent d'adresse ({count})"),
    "web.churn.note": ("{count} or more IPv4 addresses seen for the same MAC within {days} days. "
                       "The address moves; this does not say why (DHCP, several interfaces, "
                       "proxy-ARP).",
                       "{count} adresses IPv4 ou plus vues pour un même MAC en {days} jours. "
                       "L'adresse bouge ; cela ne dit pas pourquoi (DHCP, plusieurs interfaces, "
                       "proxy-ARP)."),
    "web.random.badge": ("local MAC", "MAC local"),
    "web.random.title": ("Locally administered MAC (second bit of the first byte set). Phones and "
                         "laptops use one to hide their real MAC and rotate it, so one device "
                         "can appear as several nodes; containers, virtual machines and software "
                         "interfaces use them too. The tool cannot tell which, and nothing here "
                         "says two such MACs are the same device.",
                         "MAC administré localement (deuxième bit du premier octet à 1). Les "
                         "téléphones et portables en utilisent un pour masquer leur vrai MAC et "
                         "le changent : un même appareil peut donc apparaître en plusieurs "
                         "nœuds ; les conteneurs, machines virtuelles et interfaces logicielles "
                         "en utilisent aussi. L'outil ne sait pas lequel, et rien ici ne dit que "
                         "deux de ces MAC sont le même appareil."),
    "web.random.note": ("Sorted by where they were heard. Two local MACs on one port are a "
                        "coincidence of place, not proof of one device; nothing is merged.",
                        "Triés par lieu d'écoute. Deux MAC locaux sur un même port sont une "
                        "coïncidence de lieu, pas la preuve d'un seul appareil ; rien n'est "
                        "fusionné."),
    "web.view.stale": ("{count} row(s) are memory: last seen before the last collect.",
                       "{count} ligne(s) sont de la mémoire : vues avant la dernière collecte."),
    "web.theme": ("Light or dark", "Clair ou sombre"),
    "web.positions": ("{count} positions", "{count} positions"),
    "web.more_ips": (" +{count} more", " +{count} autres"),
    "web.more_macs": ("+{count} MAC", "+{count} MAC"),
    # devices
    "hint.devices.name": (
        "sysName, cut at the first dot; ' (IP)' is added when two devices share a name. It is "
        "the join key used by the Nodes and Links tables.",
        "Le sysName, coupé au premier point ; « (IP) » est ajouté quand deux équipements portent "
        "le même nom. C'est la clé de jointure des tableaux Nœuds et Liens."),
    "hint.devices.ip": (
        "The address actually polled, the one written in the configuration or found through a "
        "neighbour.",
        "L'adresse réellement interrogée, celle de la configuration ou trouvée par un voisin."),
    "hint.devices.vendor": (
        "From the private enterprise number of sysObjectID, else from sysDescr, else from the "
        "MAC address.",
        "D'après le numéro de constructeur du sysObjectID, sinon le sysDescr, sinon l'adresse "
        "MAC."),
    "hint.devices.model": (
        "ENTITY-MIB chassis, else a pattern on sysDescr, else a vendor driver.",
        "Le châssis d'ENTITY-MIB, sinon un motif sur le sysDescr, sinon un driver constructeur."),
    "hint.devices.os": (
        "Recognised from sysDescr or sysObjectID; a driver fills the version when the standard "
        "MIBs do not give it.",
        "Reconnu d'après le sysDescr ou le sysObjectID ; un driver complète la version quand les "
        "MIB standard ne la donnent pas."),
    "hint.devices.type": (
        "Only on sure evidence: LLDP capabilities, a function MIB (printer, UPS), the "
        "sysObjectID catalogue, the OS, or set by hand. Empty means nothing proved it.",
        "Seulement sur preuve sûre : capacités LLDP, MIB de fonction (imprimante, onduleur), "
        "catalogue de sysObjectID, système, ou réglage manuel. Vide = rien ne le prouvait."),
    "hint.devices.mac": (
        "Base MAC of the device (bridge or LLDP chassis). '+n MAC' means n more addresses are "
        "known for it, one per interface: a node seen with any of them is not listed as a node.",
        "MAC de base de l'équipement (bridge ou châssis LLDP). « +n MAC » signifie que n autres "
        "adresses lui sont connues, une par interface : un nœud vu avec l'une d'elles n'est pas "
        "listé comme nœud."),
    "hint.devices.status": (
        "Result of the last collect of that device: ok, partial (a table failed), failed, or "
        "never for an address that has never answered. The reason is written beside it, and "
        "these rows are coloured: this is where the device missing from '11/12 reachable' is.",
        "Résultat de la dernière collecte de cet équipement : ok, partial (une table a échoué), "
        "failed, ou never pour une adresse qui n'a jamais répondu. La raison est écrite à côté, "
        "et ces lignes sont colorées : c'est là qu'est l'équipement manquant de "
        "« 11/12 joignables »."),
    "hint.devices.seen": ("Last time the device answered. Empty for an address that never did.",
                          "Dernière fois que l'équipement a répondu. Vide pour une adresse qui "
                          "n'a jamais répondu."),
    # nodes
    "hint.nodes.hostname_manual": (
        "Written here by hand and kept with the MAC address: it wins over the other two, and a "
        "collect never changes it. Empty it to forget it.",
        "Écrit ici à la main et conservé avec l'adresse MAC : il l'emporte sur les deux autres, "
        "et une collecte ne le change jamais. Videz-le pour l'oublier."),
    "hint.nodes.hostname_dns": (
        "The reverse lookup (PTR) of the address in the IP column: what the network says about "
        "this host. Empty when no zone holds that address — 'dns check IP' says which.",
        "La résolution inverse (PTR) de l'adresse de la colonne IP : ce que le réseau dit de cet "
        "hôte. Vide quand aucune zone ne contient cette adresse — « dns check IP » dit laquelle."),
    "hint.nodes.hostname_probe": (
        "What the host answered when asked its own name (names.probe). Weaker evidence than "
        "DNS: a host states what it likes, and the answer is dropped when the MAC it states "
        "contradicts this row's.",
        "Ce que l'hôte a répondu quand on lui a demandé son propre nom (names.probe). Preuve "
        "plus faible que le DNS : un hôte annonce ce qu'il veut, et la réponse est écartée si "
        "la MAC qu'il annonce contredit celle de cette ligne."),
    "hint.nodes.description": (
        "Written by hand, like the name, and kept with the MAC address: what it is for, where "
        "it hangs, whom to call.",
        "Écrite à la main, comme le nom, et conservée avec l'adresse MAC : à quoi ça sert, où "
        "c'est accroché, qui appeler."),
    "hint.nodes.mac": (
        "Learnt in the MAC table of a switch (BRIDGE/Q-BRIDGE) or in the ARP/NDP cache of a "
        "router or firewall. '2 positions' means the same MAC is on several lines: its roaming "
        "history, most recent first.",
        "Apprise dans la table MAC d'un commutateur (BRIDGE/Q-BRIDGE) ou dans le cache ARP/NDP "
        "d'un routeur ou d'un pare-feu. « 2 positions » signale une MAC présente sur plusieurs "
        "lignes : son historique d'itinérance, la plus récente d'abord."),
    "hint.nodes.vendor": (
        "IEEE registry, from the first half of the MAC. Empty for a locally administered "
        "address, which phones and laptops now use by default (so do containers and VMs).",
        "Registre IEEE, d'après la première moitié de la MAC. Vide pour une adresse "
        "administrée localement, ce que font aujourd'hui téléphones et portables par défaut "
        "(et aussi conteneurs et VM)."),
    "hint.nodes.ip": (
        "The elected address, then the other addresses known for that MAC behind a '+n'. The "
        "elected one is the most recent seen in an ARP/NDP cache, IPv4 preferred, dropped when "
        "another MAC claimed it later. A link-local address (fe80::) is never elected: nothing "
        "routes to it. Only the elected one is exported in nodes.csv.",
        "L'adresse élue, puis les autres adresses connues pour cette MAC derrière un « +n ». "
        "L'élue est la plus récente vue dans un cache ARP/NDP, IPv4 de préférence, écartée si "
        "une autre MAC l'a revendiquée depuis. Une adresse lien-local (fe80::) n'est jamais "
        "élue : rien ne route vers elle. Seule l'élue est exportée dans nodes.csv."),
    "hint.nodes.switch": (
        "The device whose MAC table holds that address, on an access port. Empty when the MAC is "
        "only known from an ARP cache, when every port that saw it is an uplink, or when the "
        "switch holding it is not polled.",
        "L'équipement dont la table MAC contient cette adresse, sur un port d'accès. Vide quand "
        "la MAC n'est connue que par un cache ARP, quand tous les ports qui l'ont vue sont des "
        "uplinks, ou quand le commutateur qui la porte n'est pas interrogé."),
    "hint.nodes.port": (
        "The port of that device. A port carrying many MAC addresses, or facing a neighbour "
        "switch, is treated as an uplink and never as a position.",
        "Le port de cet équipement. Un port qui porte beaucoup d'adresses MAC, ou qui fait face "
        "à un commutateur voisin, est traité comme un uplink et jamais comme une position."),
    "hint.nodes.vlan": ("From the MAC table, else the VLAN of the port (PVID).",
                        "D'après la table MAC, sinon le VLAN du port (PVID)."),
    "hint.nodes.live": (
        "A MAC table keeps what it learned for nodes.retention_days, so this list is part "
        "inventory and part memory. 'Seen at the last collect' keeps what was still there the "
        "last time every device was polled.",
        "Une table MAC garde ce qu'elle a appris pendant nodes.retention_days, donc cette liste "
        "est en partie un inventaire, en partie une mémoire. « Vues à la dernière collecte » ne "
        "garde que ce qui était encore là au dernier passage sur tous les équipements."),
    "hint.nodes.seen": (
        "Last time that position was observed, in the time zone of the server (the exports stay "
        "in UTC). A MAC may appear on several lines: that is its roaming history, most recent "
        "first.",
        "Dernière observation de cette position, dans le fuseau du serveur (les exports restent "
        "en UTC). Une MAC peut apparaître sur plusieurs lignes : c'est son historique "
        "d'itinérance, la plus récente d'abord."),
    "hint.nodes.click": (
        "Click a MAC to see why it sits there: every sighting, the ports discarded as uplinks or "
        "transit, and all its addresses.",
        "Cliquez une MAC pour savoir pourquoi elle est là : toutes les observations, les ports "
        "écartés comme uplinks ou transit, et toutes ses adresses."),
    # links
    "hint.links.devices": (
        "Both ends as announced by LLDP or CDP; a name that is not in Devices is a neighbour "
        "that is not polled (a phone, a router outside the allowed range).",
        "Les deux extrémités telles qu'annoncées par LLDP ou CDP ; un nom absent des Équipements "
        "est un voisin non interrogé (un téléphone, un routeur hors de la plage autorisée)."),
    "hint.links.protocol": (
        "LLDP, CDP, or both when the two protocols agree on the same link.",
        "LLDP, CDP, ou les deux quand les deux protocoles décrivent le même lien."),
    "hint.links.seen": ("Last collect where both ends still announced each other.",
                        "Dernière collecte où les deux extrémités s'annonçaient encore."),
    # ports and topology
    "tab.ports": ("Ports", "Ports"),
    "tab.topology": ("Topology", "Topologie"),
    "col.speed": ("SPEED", "DÉBIT"),
    "col.lag": ("AGGREGATE", "AGRÉGAT"),
    "col.macs": ("MACS", "MAC"),
    "col.neighbor": ("NEIGHBOR", "VOISIN"),
    "col.ports": ("PORTS", "PORTS"),
    "col.up": ("UP", "ACTIFS"),
    "col.neighbors": ("NEIGHBORS", "VOISINS"),
    "col.uplinks": ("UPLINKS", "UPLINKS"),
    "port.up": ("up", "actif"),
    "port.down": ("down", "inactif"),
    "port.disabled": ("disabled", "désactivé"),
    "port.uplink": ("uplink", "uplink"),
    "port.access": ("access", "accès"),
    "web.ports.title": ("Ports of {device}", "Ports de {device}"),
    "web.ports.device": ("Device", "Équipement"),
    "web.ports.choose": ("choose a device…", "choisir un équipement…"),
    "web.ports.go": ("Show", "Afficher"),
    "web.ports.all": ("All devices", "Tous les équipements"),
    "web.ports.unknown": ("No device is called \"{device}\".",
                          "Aucun équipement ne s'appelle « {device} »."),
    "web.ports.totals": ("{ports} ports, {up} up, {neighbors} with a neighbor",
                         "{ports} ports, {up} actifs, {neighbors} avec un voisin"),
    "web.ports.none": ("This device reported no port.",
                       "Cet équipement n'a signalé aucun port."),
    "web.ports.nolink": ("This device announced no neighbor: LLDP or CDP is off, or nothing "
                         "that speaks it is plugged in.",
                         "Cet équipement n'a annoncé aucun voisin : LLDP ou CDP est coupé, ou "
                         "rien qui le parle n'est branché."),
    "web.ports.unplaced": ("(local port not identified)", "(port local non identifié)"),
    "web.ports.endpoint": ("end host", "terminal"),
    "web.ports.not_polled": ("not polled", "non interrogé"),
    "web.ports.guess": ("guess", "supposé"),
    "web.ports.view.all": ("Ports ({count})", "Ports ({count})"),
    "web.ports.view.up": ("Up ({count})", "Actifs ({count})"),
    "web.ports.view.neighbors": ("With a neighbor ({count})", "Avec un voisin ({count})"),
    "web.ports.view.uplinks": ("Uplinks ({count})", "Uplinks ({count})"),
    "web.ports.view.virtual": ("With virtual interfaces (+{count})",
                               "Avec les interfaces virtuelles (+{count})"),
    "web.nodes.on_port": ("Only the nodes whose current position is {switch}, port {port}.",
                          "Seulement les nœuds dont la position actuelle est {switch}, "
                          "port {port}."),
    "hint.ports.port": ("The port name the device gives itself (ifName, else ifDescr).",
                        "Le nom que l'équipement donne au port (ifName, sinon ifDescr)."),
    "hint.ports.description": ("The description typed on the device (ifAlias).",
                               "La description saisie sur l'équipement (ifAlias)."),
    "hint.ports.status": (
        "up or down as the port reports it (ifOperStatus); disabled when it was shut down on "
        "purpose (ifAdminStatus).",
        "actif ou inactif selon le port (ifOperStatus) ; désactivé quand il a été coupé "
        "volontairement (ifAdminStatus)."),
    "hint.ports.speed": ("Negotiated speed, shown for a port that is up.",
                         "Débit négocié, affiché pour un port actif."),
    "hint.ports.vlan": ("The port's untagged VLAN (PVID), when the device states it.",
                        "Le VLAN non étiqueté du port (PVID), quand l'équipement l'indique."),
    "hint.ports.role": (
        "uplink when the merge treats the port as a link towards other switches, with the proof "
        "on hover ('guess' means the MAC count or an unpolled bridge, not a polled neighbor); "
        "access when MACs were heard on it. Empty when nothing was.",
        "uplink quand la fusion traite le port comme un lien vers d'autres switches, avec la "
        "preuve au survol (« supposé » : le nombre de MAC ou un pont non interrogé, pas un voisin "
        "interrogé) ; accès quand des MAC y ont été entendues. Vide sinon."),
    "hint.ports.lag": ("The aggregate (trunk, port-channel) this port is a member of.",
                       "L'agrégat (trunk, port-channel) dont ce port est membre."),
    "hint.ports.macs": (
        "MACs the device's own table holds on this port. Click to see the nodes placed here; "
        "that list can be shorter, because a MAC heard on an uplink is placed where it was "
        "heard closest to the host.",
        "MAC que la table de l'équipement porte sur ce port. Cliquez pour voir les nœuds placés "
        "ici ; la liste peut être plus courte, car une MAC entendue sur un uplink est placée là "
        "où elle a été entendue au plus près de l'hôte."),
    "hint.ports.neighbor": (
        "What the device announced on this port through LLDP or CDP. A polled device is a link "
        "to its own ports; a '+n' folds further neighbors on the same port (a hub, a small "
        "switch behind a phone).",
        "Ce que l'équipement a annoncé sur ce port par LLDP ou CDP. Un équipement interrogé est "
        "un lien vers ses propres ports ; un « +n » replie les autres voisins du même port (un "
        "hub, un petit switch derrière un téléphone)."),
    "hint.ports.remote_port": (
        "The neighbor's port: its name when the neighbor is polled and the port was recognized, "
        "else as announced.",
        "Le port du voisin : son nom quand le voisin est interrogé et le port reconnu, sinon tel "
        "qu'annoncé."),
    "hint.ports.protocol": ("LLDP, CDP, or both when the two agree.",
                            "LLDP, CDP, ou les deux quand ils concordent."),
    "hint.portsindex.name": ("Click a device to see its ports.",
                             "Cliquez un équipement pour voir ses ports."),
    "hint.portsindex.ip": ("The management address that was polled.",
                           "L'adresse de gestion interrogée."),
    "hint.portsindex.type": ("The label of the device; it never decides what is collected.",
                             "L'étiquette de l'équipement ; elle ne décide jamais de ce qui "
                             "est collecté."),
    "hint.portsindex.ports": ("Physical ports and aggregates; loopbacks, VLAN interfaces and "
                              "other virtual ones are not counted.",
                              "Ports physiques et agrégats ; boucles locales, interfaces VLAN "
                              "et autres interfaces virtuelles ne sont pas comptés."),
    "hint.portsindex.up": ("Ports reported up.", "Ports signalés actifs."),
    "hint.portsindex.neighbors": ("Ports on which a neighbor was announced.",
                                  "Ports sur lesquels un voisin a été annoncé."),
    "hint.portsindex.uplinks": ("Ports treated as links towards other switches.",
                                "Ports traités comme des liens vers d'autres switches."),
    "hint.portsindex.seen": ("Last time the device answered.",
                             "Dernière réponse de l'équipement."),
    "tui.topology.hint": (
        "Enter opens a device. Each device sits under the one it was reached through; a link "
        "that closes a loop is listed as 'also'. From LLDP and CDP only.",
        "Entrée ouvre un équipement. Chaque équipement est sous celui par lequel on l'a atteint ; "
        "un lien qui ferme une boucle est indiqué « aussi ». LLDP et CDP seulement."),
    "tui.topology.also": ("also {port} ↔ {other} {other_port}",
                          "aussi {port} ↔ {other} {other_port}"),
    "tui.topology.isolated": ("No link announced ({count})", "Aucun lien annoncé ({count})"),
    "tui.topology.count": ("{devices} device(s) · {links} link(s)",
                           "{devices} équipement(s) · {links} lien(s)"),
    "tui.ports.none": ("This device reported no port.", "Cet équipement n'a signalé aucun port."),
    "tui.ports.totals": ("{ports} ports, {up} up, {neighbors} with a neighbor",
                         "{ports} ports, {up} actifs, {neighbors} avec un voisin"),
    "web.no_topology": ("No device yet. Run a collect, then reload this page.",
                        "Aucun équipement pour l'instant. Lancez une collecte puis rechargez."),
    "map.view.l2": ("Links", "Liens"),
    "map.view.l3": ("Networks", "Réseaux"),
    "map.view.apps": ("Applications", "Applications"),
    "map.view.hosts": ("Hosts and guests", "Hôtes et invités"),
    "map.drawio_help": ("This drawing, to open and change in draw.io (diagrams.net)",
                        "Ce dessin, à ouvrir et modifier dans draw.io (diagrams.net)"),
    "map.search": ("Find a host, service or address…",
                   "Trouver un hôte, un service ou une adresse…"),
    "map.more": ("+{count} more", "+{count} autres"),
    "map.assumed": ("no device told its mask: /24 assumed",
                    "aucun équipement n'a donné son masque : /24 supposé"),
    "map.via": ("{who}", "{who}"),
    "map.no_app": ("No application yet", "Sans application"),
    "map.no_app_help": ("give one on the Services page", "à donner sur la page Services"),
    "map.count.l3": ("{networks} network(s) · {hosts} address(es)",
                     "{networks} réseau(x) · {hosts} adresse(s)"),
    "map.drawn": ("the {count} fullest are drawn", "les {count} plus fournis sont dessinés"),
    "map.count.apps": ("{apps} application(s) · {services} service(s)",
                       "{apps} application(s) · {services} service(s)"),
    "map.count.hosts": ("{hosts} host(s) · {guests} guest(s)",
                        "{hosts} hôte(s) · {guests} invité(s)"),
    "map.help.l3": (
        "A box is a network, as the interfaces of the devices state it; under its name, who has "
        "an address in it. A line is one device present in two networks. Click a card for its "
        "details.",
        "Une boîte est un réseau, tel que les interfaces des équipements le déclarent ; sous son "
        "nom, qui y a une adresse. Un trait relie les adresses d'un même équipement présent dans "
        "deux réseaux. Cliquez une carte pour ses détails."),
    "map.help.apps": (
        "A box is an application: the one you typed on the Services page, else the Compose "
        "project. An arrow goes from the service that calls to the one that answers. Open ports "
        "no rule recognises are not drawn.",
        "Une boîte est une application : celle saisie sur la page Services, sinon le projet "
        "Compose. Une flèche va du service qui appelle vers celui qui répond. Les ports ouverts "
        "qu'aucune règle ne reconnaît ne sont pas dessinés."),
    "map.help.hosts": (
        "A box is a server, a card is a container or a virtual machine on it; a dashed card is "
        "stopped.",
        "Une boîte est un serveur, une carte est un conteneur ou une machine virtuelle qui y "
        "tourne ; une carte en pointillés est arrêtée."),
    "map.empty.l3": ("No address known yet: run a collect.",
                     "Aucune adresse connue pour l'instant : lancez une collecte."),
    "map.empty.apps": ("No service known yet: turn on the service scan on the Services page.",
                       "Aucun service connu pour l'instant : activez le scan sur la page "
                       "Services."),
    "map.empty.hosts": (
        "No container or virtual machine known: add Docker or Proxmox on the Containers & VMs "
        "page.",
        "Aucun conteneur ni machine virtuelle connus : ajoutez Docker ou Proxmox sur la page "
        "Conteneurs & VMs."),
    "dep.title": ("What calls what", "Qui appelle qui"),
    "dep.none": ("No dependency yet: they are never guessed, you state them.",
                 "Aucune dépendance pour l'instant : elles ne sont jamais devinées, c'est vous qui "
                 "les déclarez."),
    "dep.add": ("Add a dependency", "Ajouter une dépendance"),
    "dep.how": (
        "Click the services on the drawing, in order, or choose them below.",
        "Cliquez les services sur le dessin, dans l'ordre, ou choisissez-les ci-dessous."),
    "dep.kind.path": ("Path", "Chemin"),
    "dep.kind.hub": ("Hub", "Centre"),
    "dep.help.path": ("each one calls the next", "chacun appelle le suivant"),
    "dep.help.hub": ("all the others call the first", "tous les autres appellent le premier"),
    "dep.member": ("Service {n}", "Service {n}"),
    "dep.name": ("Name (optional)", "Nom (facultatif)"),
    "dep.save": ("Add", "Ajouter"),
    "dep.remove": ("Remove", "Retirer"),
    "dep.remove_confirm": ("Remove this dependency?", "Retirer cette dépendance ?"),
    "dep.gone": ("not found by the last scans", "absent des derniers scans"),
    "dep.err.kind": ("Choose path or hub.", "Choisissez chemin ou centre."),
    "dep.err.name": ("The name is {max} characters at most.",
                     "Le nom fait {max} caractères au maximum."),
    "dep.err.member": ("{item} is not a service (example: 192.0.2.10:443).",
                       "{item} n'est pas un service (exemple : 192.0.2.10:443)."),
    "dep.err.few": ("Choose 2 to {max} services.", "Choisissez de 2 à {max} services."),
    "dep.err.twice": ("The same service is there twice.", "Le même service est présent deux "
                                                          "fois."),
    "dep.err.many": ("{max} dependencies at most.", "{max} dépendances au maximum."),
    "dep.err.unknown": ("This dependency is already gone.", "Cette dépendance n'existe plus."),
    "svc.host_note": ("Only {host}.", "Seulement {host}."),
    "web.topology.auto": ("best connected", "le mieux connecté"),
    "web.search.none": ("No row holds these words. Clear the search to see them all again.",
                        "Aucune ligne ne contient ces mots. Effacez la recherche pour tout "
                        "revoir."),
    "web.topology.root": ("Top of the drawing", "Haut du dessin"),
    "web.topology.search": ("Find a device, port or address…",
                            "Trouver un équipement, un port ou une adresse…"),
    "web.topology.endpoints": ("With end hosts", "Avec les terminaux"),
    "web.topology.count": ("{devices} device(s) · {links} link(s)",
                           "{devices} équipement(s) · {links} lien(s)"),
    "web.topology.noscript": ("The drawing needs JavaScript. The same links, as a table:",
                              "Le dessin demande JavaScript. Les mêmes liens, en tableau :"),
    "web.topology.help": (
        "Drawn from what the devices announced through LLDP and CDP, nothing else. Drag to move, "
        "scroll or pinch to zoom, click a device for its details; a dashed box is a neighbor "
        "that is not polled. Devices below the dotted line announced no link at all.",
        "Dessiné d'après ce que les équipements ont annoncé par LLDP et CDP, rien d'autre. "
        "Glissez pour déplacer, molette ou pincement pour zoomer, cliquez un équipement pour son "
        "détail ; une boîte en pointillés est un voisin non interrogé. Les équipements sous la "
        "ligne pointillée n'ont annoncé aucun lien."),
    "web.topology.ip": ("Address", "Adresse"),
    "web.topology.vendor": ("Vendor", "Constructeur"),
    "web.topology.model": ("Model", "Modèle"),
    "web.topology.os": ("System", "Système"),
    "web.topology.type": ("Type", "Type"),
    "web.topology.status": ("Last collect", "Dernière collecte"),
    "web.topology.ports": ("Ports", "Ports"),
    "web.topology.ports_up": ("{up} up of {ports}", "{up} actifs sur {ports}"),
    "web.topology.seen": ("Last seen", "Vu le"),
    "web.topology.links": ("Links", "Liens"),
    "web.topology.open": ("Open its ports →", "Voir ses ports →"),
    "web.topology.not_polled": ("Not polled: known only from what its neighbors announced.",
                                "Non interrogé : connu seulement par ce que ses voisins "
                                "annoncent."),
    "web.topology.endpoint": ("End host (phone, station…)", "Terminal (téléphone, poste…)"),
    "web.topology.close": ("Close", "Fermer"),
    "web.topology.fit": ("Fit to window", "Ajuster à la fenêtre"),
    "web.topology.zoom_in": ("Zoom in", "Zoomer"),
    "web.topology.zoom_out": ("Zoom out", "Dézoomer"),
    "web.topology.no_match": ("Nothing matches.", "Aucune correspondance."),
    "web.topology.isolated": ("No link announced", "Aucun lien annoncé"),
    "web.topology.neighbors": ("Neighbors", "Voisins"),
    "web.topology.port_names": ("Show every port name", "Afficher tous les noms de port"),
    # runs and files
    "hint.runs.result": (
        "ok, partial (a device or a table failed) or failed. A tolerated device never turns a "
        "run partial.",
        "ok, partial (un équipement ou une table a échoué) ou failed. Un équipement toléré ne "
        "rend jamais une exécution partielle."),
    "hint.runs.devices": ("Devices that answered, out of those polled.",
                          "Équipements qui ont répondu, sur ceux interrogés."),
    "hint.files.file": (
        "Written by the last export, in the output directory. Click to download.",
        "Écrit par le dernier export, dans le répertoire de sortie. Cliquez pour télécharger."),
    "web.user": ("User", "Utilisateur"),
    "web.password": ("Password", "Mot de passe"),
    "web.sign_in": ("Sign in", "Se connecter"),
    "web.sign_out": ("Sign out", "Se déconnecter"),
    "web.bad_login": ("Wrong user or password.", "Utilisateur ou mot de passe incorrect."),
    "web.too_many": ("Too many attempts. Try again in {seconds} s.",
                     "Trop de tentatives. Réessayez dans {seconds} s."),
    "web.snmp.tab": ("SNMP", "SNMP"),
    "web.snmp.title": ("SNMP connections", "Connexions SNMP"),
    "web.snmp.locked": ("Type your password again to open this page.",
                        "Retapez votre mot de passe pour ouvrir cette page."),
    "web.snmp.open": ("Open", "Ouvrir"),
    "web.snmp.intro": ("Which addresses are polled, with which credential, and why one does "
                       "not answer. A community is never shown here: the state only holds the "
                       "name of a credential, and its value stays in its file.",
                       "Quelles adresses sont interrogées, avec quel identifiant, et pourquoi "
                       "l'une ne répond pas. Une communauté n'est jamais affichée ici : l'état "
                       "ne garde que le nom d'un identifiant, sa valeur reste dans son fichier."),
    "web.snmp.add": ("Add an address", "Ajouter une adresse"),
    "web.snmp.bad_network": ("'{item}' is not an IP address or a network",
                             "« {item} » n'est ni une adresse IP ni un réseau"),
    "web.snmp.bad_address": ("'{item}' is not an IP address",
                             "« {item} » n'est pas une adresse IP"),
    "web.snmp.too_big": ("{item}: at most {max} addresses at once (a /24)",
                         "{item} : au plus {max} adresses à la fois (un /24)"),
    "web.snmp.too_many": ("at most {max} addresses at once", "au plus {max} adresses à la fois"),
    "web.snmp.no_address": ("no address given", "aucune adresse saisie"),
    "web.snmp.forget": ("Forget the MAC and ARP memory",
                        "Oublier la mémoire MAC et ARP"),
    "web.snmp.forget_why": (
        "A MAC table is remembered for weeks: an old mistake, or a device that has moved, stays "
        "visible for as long. This empties that memory — the devices, the links and the names "
        "given by hand stay — and the next collect fills it from what the network says today.",
        "Une table MAC est mémorisée pendant des semaines : une vieille erreur, ou un "
        "équipement qui a déménagé, reste visible aussi longtemps. Ceci vide cette mémoire — "
        "les équipements, les liens et les noms donnés à la main restent — et la prochaine "
        "collecte la remplit avec ce que dit le réseau aujourd'hui."),
    "web.snmp.forget_do": ("Yes, forget them", "Oui, les oublier"),
    "web.snmp.forgotten": ("Forgotten: {fdb} MAC observation(s), {arp} ARP entry(ies). "
                           "Run a collect to fill them again.",
                           "Oubliées : {fdb} observation(s) MAC, {arp} entrée(s) ARP. "
                           "Lancez une collecte pour les reconstituer."),
    "web.snmp.remove_confirm": ("Stop polling {address}? Its device and the settings made by "
                                "hand for it are removed; an address from seeds comes back at "
                                "the next collect.",
                                "Ne plus interroger {address} ? Son équipement et les réglages "
                                "faits à la main pour lui sont supprimés ; une adresse venant "
                                "des graines revient à la prochaine collecte."),
    "web.snmp.forget_confirm": ("Empty the whole MAC and ARP memory? This cannot be undone.",
                                "Vider toute la mémoire MAC et ARP ? C'est irréversible."),
    "origin.manual": ("by hand", "à la main"),
    "origin.seed": ("seed", "amorce"),
    "origin.neighbor": ("neighbour", "voisin"),
    "origin.sweep": ("sweep", "balayage"),
    "origin.state": ("remembered", "mémorisée"),
    "origin.cli": ("command line", "ligne de commande"),
    "web.snmp.added_many": ("{count} addresses will be polled from the next collect on.",
                            "{count} adresses seront interrogées dès la prochaine collecte."),
    "web.snmp.some_refused": ("{count} refused, such as {first}: {reason}.",
                              "{count} refusée(s), par exemple {first} : {reason}."),
    "web.snmp.collecting": ("A collect of these addresses has started; see Runs.",
                            "Une collecte de ces adresses a démarré ; voir Collectes."),
    "web.snmp.collect_now": ("collect them now", "les collecter maintenant"),
    "web.snmp.add_help": ("One address, several separated by commas or spaces, or a network "
                          "up to a /24. Only the allowed ranges are kept.",
                          "Une adresse, plusieurs séparées par des virgules ou des espaces, ou "
                          "un réseau jusqu'à un /24. Seules les plages autorisées sont "
                          "gardées."),
    "web.snmp.added": ("{address} will be polled from the next collect on.",
                       "{address} sera interrogée dès la prochaine collecte."),
    "web.snmp.removed": ("{address} is no longer polled.",
                         "{address} n'est plus interrogée."),
    "web.snmp.remove": ("Remove", "Retirer"),
    "web.snmp.test": ("Test", "Tester"),
    "web.snmp.testing": ("Testing {address}…", "Test de {address}…"),
    "web.snmp.any": ("whichever answers", "celui qui répond"),
    "web.snmp.save": ("Apply", "Appliquer"),
    "web.snmp.credentials_from": (
        "{count} credential(s) known: they are made and changed further down this page.",
        "{count} identifiant(s) connus : ils se créent et se modifient plus bas dans cette page."),
    "col.address": ("ADDRESS", "ADRESSE"),
    "col.origin": ("ORIGIN", "ORIGINE"),
    "col.credential": ("CREDENTIAL", "IDENTIFIANT"),
    "col.failures": ("FAILURES", "ÉCHECS"),
    "web.tab.unreachable": ("Unreachable", "Inaccessibles"),
    "web.no_unreachable": ("Nothing is out of reach: every polled address answers and every "
                           "neighbour is accounted for.",
                           "Rien n'est hors de portée : chaque adresse interrogée répond et "
                           "chaque voisin est expliqué."),
    "web.kind.all": ("Everything ({count})", "Tout ({count})"),
    "web.kind.snmp": ("SNMP ({count})", "SNMP ({count})"),
    "web.kind.neighbor": ("Neighbours ({count})", "Voisins ({count})"),
    "web.kind.names": ("Names ({count})", "Noms ({count})"),
    "kind.snmp": ("SNMP", "SNMP"),
    "kind.neighbor": ("Neighbour", "Voisin"),
    "kind.names": ("Name probe", "Sondage de nom"),
    "col.kind": ("KIND", "NATURE"),
    "col.tried": ("TRIED", "ESSAYÉ"),
    "col.why": ("WHY NOT", "POURQUOI PAS"),
    "col.attempt": ("LAST ATTEMPT", "DERNIÈRE TENTATIVE"),
    "unreach.snmp.never": ("never answered", "n'a jamais répondu"),
    "unreach.snmp.failures": ("{count} attempt(s) failed in a row",
                              "{count} tentative(s) échouée(s) d'affilée"),
    "unreach.snmp.tried": ("SNMP, {credential}", "SNMP, {credential}"),
    "unreach.snmp.every": ("every credential", "chaque identifiant"),
    "unreach.neighbor.tried": ("not attempted", "non tentée"),
    "unreach.neighbor.pending": ("nothing stops it: the next collect will try it",
                                 "rien ne l'en empêche : la prochaine collecte l'essaiera"),
    "unreach.names.outside": ("excluded, or outside the ranges where names are asked",
                              "exclu, ou hors des plages où les noms sont demandés"),
    "unreach.names.silent": ("no answer", "aucune réponse"),
    "unreach.names.dropped": ("answered, but states the MAC {mac}, which is not this row's: "
                              "the name was dropped",
                              "a répondu, mais annonce la MAC {mac}, qui n'est pas celle de "
                              "cette ligne : le nom a été écarté"),
    "unreach.names.pending": ("not asked yet: run 'names ask'",
                              "pas encore interrogé : lancez « names ask »"),
    "unreach.names.off": ("asking hosts their name is switched off (Features page)",
                          "demander leur nom aux hôtes est désactivé (page Fonctionnalités)"),
    "unreach.count": ("{snmp} address(es) that do not answer SNMP · {neighbor} neighbour(s) "
                      "not polled · {names} node(s) that state no name",
                      "{snmp} adresse(s) qui ne répondent pas en SNMP · {neighbor} voisin(s) "
                      "non interrogé(s) · {names} nœud(s) qui n'annoncent aucun nom"),
    "hint.unreachable.kind": (
        "SNMP: a polled address that does not answer. Neighbour: announced by LLDP or CDP and "
        "not polled. Name probe: a node that stated no name when asked.",
        "SNMP : une adresse interrogée qui ne répond pas. Voisin : annoncé par LLDP ou CDP et "
        "non interrogé. Sondage de nom : un nœud qui n'a annoncé aucun nom quand on le lui a "
        "demandé."),
    "hint.unreachable.tried": (
        "What was attempted: SNMP with the credential chosen for it, or every one of them; "
        "nothing for a neighbour that was never tried; the protocols asked for a node.",
        "Ce qui a été tenté : le SNMP avec l'identifiant choisi pour elle, ou avec chacun d'eux ; "
        "rien pour un voisin jamais essayé ; les protocoles demandés pour un nœud."),
    "hint.unreachable.why": (
        "The reason, in the words of the rule that decided it. An address outside "
        "discovery.allowed, a phone, a silent host: each is a different thing to fix, or to "
        "leave as it is.",
        "La raison, avec les mots de la règle qui l'a décidée. Une adresse hors de "
        "discovery.allowed, un téléphone, un hôte muet : chacun est une chose différente à "
        "corriger, ou à laisser telle quelle."),
    "web.do.collect": ("Collect", "Collecter"),
    "web.do.discover": ("Discover", "Découvrir"),
    "web.do.export": ("Export", "Exporter"),
    "web.do.push": ("Push", "Envoyer"),
    "web.do.names": ("Ask names", "Demander les noms"),
    "web.do.scan": ("Port scan", "Scan de ports"),
    "web.do.audit": ("SNMP audit", "Audit SNMP"),
    "web.snmp.audit": ("Well-known communities", "Communautés connues"),
    "web.snmp.audit_why": (
        "Asks every polled address, one by one, whether it answers to a community everybody "
        "knows ({words}), whatever credential collects it. A device that answers is open to "
        "anyone on the network: ask its manager to change the community. These words are only "
        "tried here, never used to collect.",
        "Demande à chaque adresse interrogée, une par une, si elle répond à une communauté que "
        "tout le monde connaît ({words}), quel que soit l'identifiant qui la collecte. Un "
        "équipement qui répond est ouvert à tout le réseau : demandez à son gestionnaire de "
        "changer la communauté. Ces mots ne sont essayés qu'ici, jamais utilisés pour collecter."),
    "web.snmp.audit_do": ("Run the audit", "Lancer l'audit"),
    "web.snmp.auditing": ("Audit started: reload this page in a moment.",
                          "Audit lancé : rechargez cette page dans un instant."),
    "web.snmp.audit_none": ("No audit yet.", "Pas encore d'audit."),
    "web.snmp.audit_last": (
        "Last audit {when}: {exposed} of {checked} device(s) answer to {words}.",
        "Dernier audit {when} : {exposed} équipement(s) sur {checked} répondent à {words}."),
    "web.snmp.audit_clean": ("None answers: nothing to change.",
                             "Aucun ne répond : rien à changer."),
    "web.snmp.audit_answers": ("Answers to", "Répond à"),
    "web.scan.title": ("Scan {address}", "Scan de {address}"),
    "web.scan.title.none": ("Port scan", "Scan de ports"),
    "web.scan.address": ("IP address to scan", "Adresse IP à scanner"),
    "web.scan.open": ("Continue", "Continuer"),
    "web.scan.address_hint": ("One address: the next page asks for the profile.",
                              "Une seule adresse : la page suivante demande le profil."),
    "web.scan.profile": ("Profile", "Profil"),
    "web.scan.profile.quick": ("Quick: 100 ports, a few seconds",
                               "Rapide : 100 ports, quelques secondes"),
    "web.scan.profile.common": ("Common: 1000 ports and versions, about a minute",
                                "Courant : 1000 ports et versions, environ une minute"),
    "web.scan.profile.all": ("All: 65535 ports and versions, many minutes",
                             "Tous : 65535 ports et versions, de nombreuses minutes"),
    "web.scan.start": ("Scan this address", "Scanner cette adresse"),
    "web.scan.hint": (
        "A TCP scan from this machine, by nmap without privilege: it connects to ports and "
        "changes nothing on the device. An IPS may flag it, so ask first.",
        "Un scan TCP depuis cette machine, par nmap sans privilège : il se connecte à des ports "
        "et ne change rien sur l'équipement. Un IPS peut le signaler, prévenez d'abord."),
    "web.scan.no_nmap": (
        "nmap is not installed in this container: rebuild the image "
        "(docker compose up -d --build).",
        "nmap n'est pas installé dans ce conteneur : reconstruisez l'image "
        "(docker compose up -d --build)."),
    "web.scan.last": ("Last scan: {when}, profile {profile}",
                      "Dernier scan : {when}, profil {profile}"),
    "web.scan.none": ("This address has not been scanned.", "Cette adresse n'a pas été scannée."),
    "web.scan.down": ("The host did not answer.", "L'hôte n'a pas répondu."),
    "web.scan.suspect": (
        "Not trusted: these ports are not shown as the host's own.",
        "Non fiable : ces ports ne sont pas présentés comme ceux de l'hôte."),
    "web.scan.nothing_open": ("Nothing open was found", "Aucun port ouvert n'a été trouvé"),
    "web.scan.bad": ("{text} is not an IP address.", "{text} n'est pas une adresse IP."),
    "web.scan.refused": ("This address is never scanned ({reason}).",
                         "Cette adresse n'est jamais scannée ({reason})."),
    "web.snmp.refused": (
        "{address} is {reason}: the interface does not send SNMP there. Add it from a shell "
        "(snowth_my_net device add) if it is meant.",
        "{address} est {reason} : l'interface n'y envoie pas de SNMP. Ajoutez-la depuis un "
        "shell (snowth_my_net device add) si c'est voulu."),
    "web.import.link": ("Import names from a CSV", "Importer des noms depuis un CSV"),
    "web.import.title": ("Import names", "Importer des noms"),
    "web.import.s1": ("Get the list.", "Récupérer la liste."),
    "web.import.template": ("Download the {count} nodes as a CSV",
                            "Télécharger les {count} nœuds en CSV"),
    "web.import.s1.note": (
        "MAC, current name, then the address and the vendor to help you (not read back).",
        "MAC, nom actuel, puis l'adresse et le fabricant pour vous aider (non relus)."),
    "web.import.s2": ("Fill the name column", "Remplir la colonne des noms"),
    "web.import.s2.note": (
        "in your spreadsheet; a line with no name changes nothing. You can also add MACs.",
        "dans votre tableur ; une ligne sans nom ne change rien. Vous pouvez aussi ajouter "
        "des MAC."),
    "web.import.s3": ("Send it back", "Le renvoyer"),
    "web.import.check": ("Check the file", "Vérifier le fichier"),
    "web.import.file": ("Nothing is written yet. At most {size} KiB.",
                        "Rien n'est écrit pour l'instant. {size} Kio au plus."),
    "web.import.hint": (
        "The MAC is in the first column and the name in the second (, or ;). A MAC that "
        "already has a name is updated, any other is added; one the network has not shown yet "
        "is kept and appears once it is seen. An empty name erases nothing.",
        "La MAC est en première colonne et le nom en seconde (, ou ;). Une MAC qui a déjà "
        "un nom est mise à jour, toute autre est ajoutée ; une MAC que le réseau n'a pas encore "
        "montrée est gardée et apparaît dès qu'elle est vue. Un nom vide n'efface rien."),
    "web.import.nofile": ("No file received: choose a CSV file.",
                          "Aucun fichier reçu : choisissez un fichier CSV."),
    "web.import.preview": (
        "Nothing has been written yet. This is what applying the file would do.",
        "Rien n'a encore été écrit. Voici ce que ferait l'application du fichier."),
    "web.import.apply": ("Apply {count} change(s)", "Appliquer {count} changement(s)"),
    "web.import.other": ("Choose another file", "Choisir un autre fichier"),
    "web.import.nothing": ("Nothing to change in this file.",
                           "Rien à changer dans ce fichier."),
    "web.import.errors": (
        "{count} line(s) cannot be used and will be skipped; the others can be applied.",
        "{count} ligne(s) inutilisable(s), sautée(s) ; les autres peuvent être appliquées."),
    "web.import.done": ("Done. The names are written.", "Terminé. Les noms sont écrits."),
    "web.import.log": ("Download the log (CSV)", "Télécharger le log (CSV)"),
    "web.import.back": ("Back to the nodes", "Retour aux nœuds"),
    "web.import.more": ("The first {shown} of {total} lines are shown; the log holds all.",
                        "Les {shown} premières lignes sur {total} sont montrées ; le log les "
                        "contient toutes."),
    "web.import.r.error": ("error", "erreur"),
    "web.import.r.updated": ("updated", "mis à jour"),
    "web.import.r.added": ("added", "ajouté"),
    "web.import.r.skipped": ("skipped", "ignoré"),
    "web.import.r.unchanged": ("unchanged", "inchangé"),
    "web.import.d.mac": ("not a MAC address", "pas une adresse MAC"),
    "web.import.d.column": ("no second column: the name", "pas de seconde colonne : le nom"),
    "web.import.d.empty": ("no name on this line: nothing is changed",
                           "pas de nom sur cette ligne : rien n'est changé"),
    "web.import.d.same": ("already named so", "déjà nommée ainsi"),
    "web.import.d.unseen": ("not seen on the network yet", "pas encore vue sur le réseau"),
    "web.import.d.dup": ("MAC already on line {line}: this line is ignored",
                         "MAC déjà à la ligne {line} : cette ligne est ignorée"),
    "web.import.d.long": ("a name is at most {size} characters",
                          "un nom fait au plus {size} caractères"),
    "web.import.c.line": ("Line", "Ligne"),
    "web.import.c.before": ("Before", "Avant"),
    "web.import.c.name": ("Name", "Nom"),
    "web.import.c.result": ("Result", "Résultat"),
    "web.import.c.detail": ("Detail", "Détail"),
    "web.scan.mass.title": ("Many addresses at once", "Beaucoup d'adresses à la fois"),
    "web.scan.mass.hint": (
        "A network is scanned from a shell, not from this page: the same command and the same "
        "rules (discovery.allowed), and the results appear here afterwards. Replace the network "
        "and the profile (quick, common, all).",
        "Un réseau se scanne depuis un shell, pas depuis cette page : la même commande et les "
        "mêmes règles (discovery.allowed), et les résultats apparaissent ici ensuite. Remplacez "
        "le réseau et le profil (quick, common, all)."),
    "col.proto": ("PROTOCOL", "PROTOCOLE"),
    "col.service": ("SERVICE", "SERVICE"),
    "col.product": ("PRODUCT", "PRODUIT"),
    "col.version": ("VERSION", "VERSION"),
    "web.do.title": ("Run now", "Lancer maintenant"),
    "web.do.running": ("{what} running for {seconds} s…", "{what} en cours depuis {seconds} s…"),
    "web.do.busy": ("Something is already running.", "Quelque chose tourne déjà."),
    "web.do.last": ("Last: {what}, {status}, {seconds} s in all — {detail}",
                    "Dernier : {what}, {status}, {seconds} s en tout — {detail}"),
    "web.do.ok": ("done", "terminé"),
    "web.do.running_now": ("running", "en cours"),
    "job.collect": ("{reachable}/{devices} devices, {errors} error(s)",
                    "{reachable}/{devices} équipements, {errors} erreur(s)"),
    "job.collect_none": ("none of the {devices} device(s) answered",
                         "aucun des {devices} équipement(s) n'a répondu"),
    "job.names": ("{answered}/{nodes} node(s) named by the host",
                  "{answered}/{nodes} nœud(s) nommé(s) par l'hôte"),
    "job.scan_one": ("{ports} open port(s) on {address}",
                     "{ports} port(s) ouvert(s) sur {address}"),
    "job.scan_many": ("{ports} open port(s) on {count} addresses",
                      "{ports} port(s) ouvert(s) sur {count} adresses"),
    "job.audit": ("{exposed}/{checked} device(s) answer to a well-known community",
                  "{exposed}/{checked} équipement(s) répondent à une communauté connue"),
    "job.export": ("{count} file(s) written", "{count} fichier(s) écrit(s)"),
    "job.push": ("{ok}/{count} file(s) accepted", "{ok}/{count} fichier(s) accepté(s)"),
    "job.stopped": ("stopped after {seconds} s", "arrêté après {seconds} s"),
    "job.odd": ("the command's report has an unexpected shape",
                "le rapport de la commande a une forme inattendue"),
    "web.do.partial": ("partial", "partiel"),
    "web.do.failed": ("failed", "échec"),
    "web.do.hint": ("The same commands as in a shell, one at a time. The scheduler keeps its "
                    "own pace.",
                    "Les mêmes commandes qu'en ligne de commande, une à la fois. Le "
                    "planificateur garde son propre rythme."),
    "web.name.title": ("Name", "Nom"),
    "web.description.title": ("Description", "Description"),
    "web.name.hint": ("Given by hand, kept with the MAC address: a collect never changes it.",
                      "Donné à la main, conservé avec l'adresse MAC : une collecte ne le "
                      "change jamais."),
    "web.name.save": ("Save", "Enregistrer"),
    "web.name.placeholder": ("printer, desk of…, camera", "imprimante, poste de…, caméra"),
    "web.name.empty_clears": ("Leave empty to forget the name.",
                              "Laissez vide pour oublier le nom."),
    "web.password.title": ("Your password", "Votre mot de passe"),
    "web.password.current": ("Current password", "Mot de passe actuel"),
    "web.password.new": ("New password", "Nouveau mot de passe"),
    "web.password.again": ("New password (again)", "Nouveau mot de passe (à nouveau)"),
    "web.password.save": ("Save", "Enregistrer"),
    "web.password.rule": ("At least {min} characters.", "Au moins {min} caractères."),
    "web.password.mismatch": ("The two passwords differ.",
                              "Les deux mots de passe sont différents."),
    "web.password.wrong": ("The current password is wrong.",
                           "Le mot de passe actuel est incorrect."),
    "web.password.forced": ("Choose your own password to go on: this one was invented by the "
                            "interface and printed in the log.",
                            "Choisissez votre propre mot de passe pour continuer : celui-ci a "
                            "été inventé par l'interface et écrit dans le journal."),
    "web.password.from_file": ("The password of this account comes from a file set in the "
                               "configuration (password_file): change it there.",
                               "Le mot de passe de ce compte vient d'un fichier indiqué dans la "
                               "configuration (password_file) : changez-le là."),
}
STRINGS.update(WEB)

EXPLAIN = {
    # explain <mac|ip>: the same text in the CLI (English) and in the interface (its language)
    "xp.not_found": ("{query}: not seen in any MAC or ARP table within the retention period",
                     "{query} : vue dans aucune table MAC ou ARP pendant la rétention"),
    "xp.title": ("MAC {mac} — {vendor} ({kind})", "MAC {mac} — {vendor} ({kind})"),
    "xp.given_name": ("Named by hand: {name}", "Nommée à la main : {name}"),
    "xp.given_description": ("Description: {text}", "Description : {text}"),
    "xp.probed": ("Name the host states about itself: {name} ({source})",
                  "Nom que l'hôte annonce sur lui-même : {name} ({source})"),
    "xp.hostname": ("Hostname used: {name} ({source})",
                    "Nom d'hôte retenu : {name} ({source})"),
    "xp.hostname_clash": (
        "The hand-written hostname and the DNS one disagree: one of them is wrong",
        "Le nom d'hôte écrit à la main et celui du DNS diffèrent : l'un des deux est faux"),
    "xp.hostname_clash_probed": (
        "The name the host states about itself and the DNS one disagree: one of them is wrong",
        "Le nom que l'hôte donne de lui-même et celui du DNS diffèrent : l'un des deux est faux"),
    "xp.src.manual": ("written by hand", "écrit à la main"),
    "xp.src.dns": ("reverse DNS", "DNS inverse"),
    "xp.src.snmp": ("sysName, reported by the polled device",
                    "sysName, rapporté par l'équipement interrogé"),
    "xp.src.netbios": ("NetBIOS, stated by the host", "NetBIOS, annoncé par l'hôte"),
    "xp.src.llmnr": ("LLMNR, stated by the host", "LLMNR, annoncé par l'hôte"),
    "xp.src.mdns": ("mDNS, stated by the host", "mDNS, annoncé par l'hôte"),
    "xp.is_the_mac": ("(this MAC rewritten: it reaches nothing)",
                      "(cette MAC réécrite : elle ne joint rien)"),
    "xp.link_local": ("(link-local: valid on that segment only)",
                      "(lien-local : valable sur ce segment seulement)"),
    "xp.vendor_unknown": ("unknown vendor", "constructeur inconnu"),
    "xp.random": ("locally administered (random or virtual)",
                  "administrée localement (aléatoire ou virtuelle)"),
    "xp.universal": ("universally administered", "administrée mondialement"),
    "xp.not_node": ("Not a node: {reason}", "Pas un nœud : {reason}"),
    "xp.position": ("Current position", "Position actuelle"),
    "xp.position_value": ("{where}{vlan} — last seen {when}",
                          "{where}{vlan} — vue pour la dernière fois {when}"),
    "xp.position_none": ("none (no access port known)", "aucune (aucun port d'accès connu)"),
    "xp.vlan": (" VLAN {vlan}", " VLAN {vlan}"),
    "xp.rule": ("Rule", "Règle"),
    "xp.rule_access": ("access port ({count} MAC(s) on the port)",
                       "port d'accès ({count} MAC sur le port)"),
    "xp.rule_transit": ("; {count} simultaneous sighting(s) set aside as transit, in favour of "
                        "the port that still lists the MAC, else the one with the fewest MACs "
                        "(window {minutes} min)",
                        " ; {count} observation(s) simultanée(s) écartée(s) comme transit, au "
                        "profit du port qui liste encore la MAC, sinon de celui qui porte le "
                        "moins de MAC (fenêtre {minutes} min)"),
    "xp.rule_uplinks": ("; {count} uplink sighting(s) discarded",
                        " ; {count} observation(s) sur uplink écartée(s)"),
    "xp.rule_fallback": ("seen only on soft uplinks: placed on the one with the fewest MACs "
                         "(uplink_fallback)",
                         "vue seulement sur des uplinks souples : placée sur celui qui porte le "
                         "moins de MAC (uplink_fallback)"),
    "xp.rule_uplinks_only": ("seen only on uplinks: no position (set nodes.uplink_fallback, or "
                             "declare the port in access_ports)",
                             "vue seulement sur des uplinks : pas de position (activez "
                             "nodes.uplink_fallback, ou déclarez le port dans access_ports)"),
    "xp.rule_left": ("no position: the access port(s) it was on no longer list it, and an "
                     "uplink heard it later",
                     "pas de position : le ou les ports d'accès où elle était ne la listent "
                     "plus, et un uplink l'a entendue depuis"),
    "xp.rule_uplinks_hard": ("seen only on uplinks, at least one of them certain: no position "
                             "(declare the port in access_ports if it is an access port)",
                             "vue seulement sur des uplinks, dont l'un au moins est certain : "
                             "pas de position (déclarez le port dans access_ports si c'est un "
                             "port d'accès)"),
    "xp.rule_arp_only": ("never seen in a MAC table: known from ARP only",
                         "jamais vue dans une table MAC : connue par l'ARP seulement"),
    "xp.fdb_title": ("MAC table sightings (retention {days} d)",
                     "Observations dans les tables MAC (rétention {days} j)"),
    "xp.none": ("  none", "  aucune"),
    "xp.verdict_current": ("current position", "position actuelle"),
    "xp.verdict_previous": ("previous position (roaming)", "position précédente (itinérance)"),
    "xp.verdict_fallback": ("behind soft uplink: {reasons}",
                            "derrière un uplink souple : {reasons}"),
    "xp.verdict_transit": ("transit (same time on {where}, which the rule prefers)",
                           "transit (au même moment sur {where}, que la règle préfère)"),
    "xp.verdict_left": ("left: the device no longer lists it here, and an uplink heard it later",
                        "quitté : l'équipement ne le liste plus ici et un uplink l'a vu depuis"),
    "xp.verdict_uplink": ("uplink: {reasons}", "uplink : {reasons}"),
    "xp.arp_title": ("ARP sightings", "Observations ARP"),
    "xp.last": ("last", "vue"),
    "xp.current_ip": ("← current IP", "← IP actuelle"),
    "xp.superseded": ("superseded (now {mac})", "remplacée (maintenant {mac})"),
    "xp.dns": ("DNS  {name}", "DNS  {name}"),
    "xp.dns_none": ("(no PTR name cached)", "(aucun nom PTR en cache)"),
    # why a port is an uplink or an access port (codes come from the merge)
    "xp.reason.config": ("declared in uplinks", "déclaré dans uplinks"),
    "xp.reason.config_access": ("declared in access_ports", "déclaré dans access_ports"),
    "xp.reason.lag": ("link aggregation", "agrégation de liens"),
    "xp.reason.mac_count": ("{detail}", "trop de MAC ({detail})"),
    "xp.reason.neighbor_managed": ("neighbor {detail}", "voisin {detail}"),
    "xp.reason.neighbor_infra": ("neighbor {detail}", "voisin {detail}"),
    # why a MAC is not a node
    "xp.excl.multicast": ("multicast or broadcast address", "adresse multicast ou broadcast"),
    "xp.excl.device_mac": ("MAC of a polled device ({detail})",
                           "MAC d'un équipement interrogé ({detail})"),
    "xp.excl.ignored_mac": ("listed in nodes.ignore_macs", "listée dans nodes.ignore_macs"),
    "xp.excl.link_local_only": (
        "known by nothing but a link-local address, in a neighbour cache: no port, and nothing "
        "to reach it by (nodes.include_link_local_only to list it anyway)",
        "connue par rien d'autre qu'une adresse lien-local, dans un cache de voisinage : aucun "
        "port, et rien pour la joindre (nodes.include_link_local_only pour la lister quand "
        "même)"),
    "xp.excl.ignored_prefix": ("matches nodes.ignore_mac_prefixes ({detail})",
                               "correspond à nodes.ignore_mac_prefixes ({detail})"),
}
STRINGS.update(EXPLAIN)


def detect_language(setting: str = "auto") -> str:
    if setting in ("en", "fr"):
        return setting
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return "fr" if value.lower().startswith("fr") else "en"
    return "en"


class Translator:
    def __init__(self, lang: str) -> None:
        self.lang = lang
        self._index = 1 if lang == "fr" else 0

    def __call__(self, key: str, default: str | None = None, **kwargs: object) -> str:
        if default is not None and key not in STRINGS:
            return default                 # a stored word this table does not translate
        text = STRINGS[key][self._index]
        return text.format(**kwargs) if kwargs else text
