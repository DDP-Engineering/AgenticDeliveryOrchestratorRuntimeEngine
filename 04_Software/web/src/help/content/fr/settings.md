# Paramètres du projet

L’onglet Paramètres d’un projet liste les règles de fonctionnement qu’ADORE lui applique : quels tickets il prend en charge, ses limites, la façon dont il publie et l’agent qu’il utilise. Les administrateurs modifient plusieurs paramètres et les enregistrent ensemble ; les développeurs les lisent.

Ces paramètres appartiennent au projet sélectionné. Création, Paramètres, imports et CLI partagent limites et valeurs par défaut : 40 lancements, 8 heures actives, 500 fichiers et 50 minutes par tentative. La durée admise est de 60 à 14400 secondes, plafonnée à 3000 pour ChatGPT. Le plafond de coût déclaré vaut 0 par défaut (désactivé) ; 0 ne désactive pas les autres budgets. Les limites par étape sont prioritaires. Une tentative en cours garde son délai ; les budgets actuels s’appliquent avant la suivante sans remettre la consommation à zéro. La clarification prévoit 10 tours et 7 jours. L’exécution locale utilise le compte réel du serveur ; aucun sélecteur de compte ni délai de suppression des conteneurs en attente n’est configurable.

## Périmètre Azure du dépôt et des tickets {#azure-settings}

Azure DevOps Services ajoute **URL de l’organisation**, **Projet Azure**, **Chemin de zone des Work Items**, **Types de Work Items autorisés** et **États terminaux des Work Items** dans Dépôt. Utilisez les noms natifs exacts, un par ligne. Réservez une sous-zone exacte et distincte au dépôt. La priorité native ne remplace pas les tags. Les réviseurs sont des GUID d’identité Azure. La révision utilise les labels PR ; prise en charge et approbation utilisent les tags des Work Items. Les administrateurs prévisualisent et appliquent selon les mêmes règles de pause et d’inactivité ; les développeurs ne modifient pas. La configuration de l’exécuteur reste séparée. Une CI illisible reste inconnue, jamais réussie.

## Où trouver les Paramètres {#where}

Ouvrez [Projets](/projects), choisissez un projet et sélectionnez l’onglet **Paramètres**. Les onglets sont Résumé, Paramètres, Tâches, Tickets, Statistiques, Historique et, pour les administrateurs, Accès.

Les paramètres enregistrés s’actualisent toutes les 15 secondes quand l’onglet du navigateur est visible. L’actualisation se met en pause en cas de modification non enregistrée, d’enregistrement ou d’abandon en cours. L’actualisation se met aussi en pause pendant la saisie d’un tarif ou d’une clé API et pendant la connexion ChatGPT.

Les administrateurs peuvent modifier. Les développeurs qui ont accès au projet voient **Paramètres en lecture seule**, sans boutons Modifier et sans secrets ni paramètres financiers. Chaque projet possède sa surveillance, son environnement, son modèle, ses limites et ses règles. Les comptes, l’audit, la connexion ChatGPT commune et le service restent globaux.

## Groupes de paramètres {#groups}

Chaque groupe est fermé à l’ouverture des Paramètres, et le nombre à côté de son nom compte ses lignes.

| Groupe | Ce qu’il contrôle |
|---|---|
| Dépôt | Forge et dépôt, connexion Gitea, **Branche cible** (base des nouvelles tâches et destination des PR/MR), le modèle de nom de branche des tâches avec une règle de nommage facultative et un exemple en direct, ainsi que le nom affiché de l’agent, son nom de ressource et l’adresse e-mail de l’auteur des commits. |
| Tickets | **Étiquette de disponibilité pour la prise en charge**, **Étiquette d’exclusion de la prise en charge**, les **Étiquettes de statut** repliées, la fréquence à laquelle ADORE interroge la forge, la nécessité ou non de critères d’acceptation ou d’une étiquette de priorité, et le type de tâche par défaut. Voir [Tickets et prise en charge automatique](/help/tickets#labels). |
| Implémentation | Limites par tâche : **Limite de tâches actives**, **Nombre maximal de lancements de l’exécuteur par tâche**, **Limite de temps de travail actif (secondes)**, **Plafond de coût de la tâche (USD)**, **Nombre maximal de fichiers modifiés par tâche** et **Limite de temps par tentative d’étape (secondes)**. Il contient aussi **Clarifications**, **Reprise après erreur** avec **Diagnostic des échecs**, **Limites de temps avancées par étape** et **Publier les commits de progression**. |
| PR/MR et revue | **Demander une revue à**, **État de la PR/MR à la publication** (Brouillon ou Prête pour revue), **Exiger une approbation humaine avant PR/MR** et l’étiquette d’approbation, **Vérification avant la PR** pour les travaux directs, **Supprimer la branche après la fusion humaine**, les tours de révision et **Action en cas d’échec des vérifications CI de la PR/MR** (Réparation automatique, Notifier uniquement ou Ignorer). |
| Statistiques | **Enregistrer les mesures des tâches terminées** et **Enregistrer les jetons déclarés par l’agent**. **Fichier de la base de statistiques** est affiché à titre d’information seulement. |
| Agent et modèle | Fournisseur, modèle, authentification et **Tester la connexion IA** [Exécuteurs et modèles](/help/executors). |
| Détails techniques | Valeurs d’installation en lecture seule, comme le dossier d’état des tâches, le chemin du dépôt local et les dossiers de travail des tâches. Elles se modifient dans le `config.toml` du projet sur le serveur, et changer un chemin ne déplace pas les données existantes. |

## Valeurs et aide {#values}

Chaque ligne a un libellé, une description toujours visible, une **Valeur active** et une **Valeur par défaut d'ADORE**. La description indique ce que contrôle le paramètre, son unité ou ses valeurs admises, et l’effet d’une modification, ou précise qu’il est réservé et inutilisé. Il n’y a pas de bouton d’aide séparé.

Un badge **Par défaut** signifie que le `config.toml` du projet ne définit pas la valeur : le défaut d’ADORE s’applique. La modifier écrit une valeur pour ce projet seulement. Une ligne marquée **Non modifiable ici** se change dans le `config.toml` sur le serveur. Une ligne marquée **À appliquer seulement avec la sélection suspendue et sans tâche active** exige la condition supplémentaire décrite ci-dessous.

Choisissez **Installé sur le serveur** pour utiliser le Pi géré par ADORE sous le compte système actuel. Le **PATH des outils du projet** facultatif sélectionne leurs dossiers. Voir [Installer Pi sur le serveur](/help/executors#installed-executors).

## Modification {#editing}

La barre **Enregistrer** et **Annuler les modifications** apparaît seulement pour des changements non enregistrés ou récupérés, pendant l’enregistrement ou en cas d’erreur à résoudre. Elle disparaît après enregistrement ou abandon réussi. Ouvrir un éditeur sans changer la valeur ne l’affiche pas.

1. Choisissez **Modifier** à côté de chaque valeur à changer. Vous pouvez modifier plusieurs paramètres dans différents groupes.
2. Utilisez le bouton unique **Enregistrer** au-dessus des groupes. Il est actif seulement si des valeurs changent et si toutes les modifications sont valides.
3. Pour les changements importants, **Confirmer les modifications importantes** affiche le projet, les valeurs modifiées et les effets. Choisissez **Enregistrer les modifications**, ou **Continuer la modification** pour revenir sans enregistrer.

Règles applicables :

- **Annuler les modifications** efface toutes les modifications non enregistrées. Annuler la confirmation les conserve sans créer de candidat enregistré.
- L’enregistrement est lié à la configuration modifiée. Une révision périmée bloque l’enregistrement et conserve vos saisies . Abandonnez vos modifications pour recharger les paramètres enregistrés avant de recommencer. Les modifications concurrentes provoquent un conflit.
- Le serveur vérifie toute la configuration et enregistre les changements ensemble. Un enregistrement révisé des seuls budgets permet aussi les tâches en attente de clarification, sans conducteur actif ni opération inachevée. Les autres paramètres exigent des tâches terminées. Un échec conserve vos saisies et le candidat préparé.
- Les changements d’identité ou d’environnement exigent aussi la surveillance en pause. Choisissez **Suspendre la surveillance** dans Résumé et laissez le travail actif se terminer ; la pause n’interrompt pas une tâche.
- Les budgets s’appliquent avant la prochaine tentative ou reprise, en conservant consommation et progression. Voir [Budgets du travail](#budgets).

Les valeurs modifiables non enregistrées restent dans cet onglet pour le même compte et projet pendant la navigation et le rechargement. **Abandonner les modifications** les supprime ; la déconnexion efface les brouillons. Les identifiants restent dans leurs éditeurs distincts. Si le stockage du navigateur est indisponible, gardez la page ouverte ou abandonnez le brouillon. Une révision serveur modifiée bloque Enregistrer jusqu’à l’abandon et au rechargement.

Les enregistrements et vérifications sont séparés des tâches et des longues préparations. Attendez le résultat confirmé avant de considérer un changement enregistré. La pause/reprise de la surveillance et le signal d’annulation ne nécessitent pas de place libre. Un changement incompatible reste préparé pour ce projet avec un conflit explicite ; les tâches actives et les autres projets gardent leurs paramètres.

## TOML d’origine {#toml}

À côté de Paramètres du projet, les administrateurs disposent de **Voir la configuration brute** et **Exporter la configuration brute**. L’aperçu affiche le TOML enregistré exact dans un dialogue refermable. Les modifications en attente, fichiers d’environnement séparés, identifiants externes et données des tâches en cours sont exclus. Un TOML seul peut contenir des valeurs en clair : traitez-le comme un secret ; l’export de build complet refuse les identifiants en clair.

Choisissez **Exporter la configuration brute**, sélectionnez la destination et enregistrez. Les projets en conteneur exportent un ZIP avec la configuration enregistrée et la définition complète de l’image. Les projets natifs enregistrent `config.toml`. Aucun dialogue de réglage de l’export ne s’ouvre. Sans sélecteur de destination, les préférences habituelles de téléchargement du navigateur s’appliquent. Sélectionnez directement ce ZIP dans Projets → Importer la configuration brute pour importer la configuration et les recettes ensemble, avec validation automatique.

Les administrateurs gèrent les sources séparément dans **Détails techniques → Définition de l’image**. Sélectionnez un Dockerfile ou ZIP dans **Fichier de définition** ; il est vérifié automatiquement. **Enregistrer la recette** le conserve et **Changer la définition** le remplace. Ajoutez aussi ici les bases locales manquantes. La base standard de l’exécuteur ADORE est incluse automatiquement.

Les définitions sont conservées par image et partagées entre les projets qui l’utilisent. Enregistrer une recette ne reconstruit pas l’image, ne change pas les paramètres et ne redémarre pas les tâches. Le ZIP contient toutes les sources déclarées des bases locales et un fichier Compose pour construire sur un autre serveur. Les images binaires et paquets ajoutés ensuite par l’agent sont exclus. Les registres et sources de paquets doivent y être accessibles.

Si une recette est corrompue, la fenêtre indique quoi supprimer sur le serveur pour recommencer. Réinitialiser le catalogue supprime les définitions d’image enregistrées pour tous les projets ; configurations, identifiants et tâches restent inchangés. ADORE ne supprime jamais ces données automatiquement.

## Administration de l’environnement du conteneur {#system-packages}

Les administrateurs activent **Autoriser l’administration de l’environnement par l’agent** dans **Settings → Agent and model**. Désactivée par défaut, cette permission concerne les conteneurs. Pi peut utiliser `sudo -n` pour installer les dépendances et configurer l’environnement, y compris les droits des outils ; les fichiers du projet restent détenus par l’utilisateur normal. L’accès réseau reste distinct. Lancez une nouvelle tâche après modification. Les dépendances restent dans ce conteneur, pas dans l’image de base.

Les nouveaux conteneurs autorisés utilisent une politique seccomp commune permettant les sandbox applicatifs et 512 Mio de mémoire partagée sauf configuration contraire. Sur un hôte AppArmor, l’administrateur doit installer la politique adore-executor fournie sur l’hôte du runtime. Aucun sandbox applicatif n’est désactivé. Les vérifications Windows natives nécessitent Windows. L’accès administratif inclut les fichiers de projet montés, pas l’administration de l’hôte.

## Budgets du travail {#budgets}

Le détail affiche **Lancements de l’exécuteur** (par exemple 9 / 20) et **Travail actif (secondes)** avec les limites actuelles du projet, indépendamment des statistiques de jetons. À 90 %, il signale une limite proche ; à la limite, il demande de l’augmenter avant la reprise. La limite initiale est 20 dans l’inscription et `adore init`.

Les administrateurs peuvent suivre **Ajuster les budgets dans les paramètres du projet**, ouvrir **Implémentation**, modifier uniquement les budgets, choisir **Enregistrer** et confirmer les valeurs exactes. Cet enregistrement révisé est permis pendant une attente de clarification, sans conducteur actif ni opération inachevée. Les autres paramètres gardent leurs contrôles habituels ; les développeurs restent en lecture seule.

Les budgets sont relus avant chaque tentative, reprise ou relance. Une tentative en cours garde son délai. Le travail actif est cumulé entre relances, réponses et révisions ; l’attente est exclue. Augmenter une limite conserve le travail consommé, la tâche et la progression. Une tâche échouée par épuisement exige toujours **Relancer** après ajustement. Une configuration invalide ou absente bloque les tentatives suivantes jusqu’à correction.

Si les limites actuelles sont illisibles, le détail conserve la consommation, les preuves et les actions de reprise. Les limites affichent — avec un avis d’indisponibilité ; aucune valeur par défaut n’est supposée. Corrigez la configuration avant de relancer.


**Implémentation** (`build`) utilise `workflow.stage_timeout_overrides` ou `budgets.per_gate_timeout_seconds`. Avec AEGIS, **Validation** (`validate`) limite aussi la session de l’agent. ADORE ne lance aucun test supplémentaire ; l’agent choisit les contrôles locaux et CI selon les instructions du dépôt.


## Capacité du projet {#project-capacity}

**Limite de tâches actives** dans Implémentation est l’unique limite parallèle du projet (`polling.max_concurrent_runs`), **1** par défaut. Surveillance, exécution locale ou conteneur, moteur Docker/Podman/WSL, image, préparation, agent, modèle, budgets et politiques appartiennent à ce projet. Un projet occupé ne bloque pas l’enregistrement des autres.

Une limite réduite préparée retient déjà les nouveaux démarrages et reprises jusqu’à ce que l’occupation passe sous la limite ; les tâches déjà en cours continuent ; les réservations en file attendent une place d’exécution. Elle n’augmente jamais la limite active. L’application sûre attend les travaux inachevés ; la valeur enregistrée et le candidat restent visibles jusqu’à Enregistrer ou Abandonner les modifications.

Les brouillons de connexion sont conservés uniquement s’ils sont valides. Corrigez une adresse invalide ou gardez-la en mémoire ; les identifiants ne sont jamais conservés dans le brouillon.

## Choisir le workflow {#workflow-choice}

**Workflow par défaut** dans **Implémentation** définit `workflow.mode` : `auto` détecte AEGIS et refuse une installation inutilisable ; `direct` ignore AEGIS pour les nouvelles tâches. Démarrer et Recommencer remplacent ce défaut par tâche. `workflow.default_kind` choisit uniquement le type de tâche AEGIS.
