# Ajouter un dépôt

L’approbation humaine avant publication est activée par défaut. Les administrateurs peuvent modifier **Exiger une approbation humaine avant PR/MR** dans Paramètres. Si elle est désactivée, ADORE contrôle l’actualité du candidat et de la cible avant publication ; les tests du dépôt restent à la charge de l’agent.

Ajoutez un dépôt comme projet pour qu’ADORE puisse prendre en charge ses tickets prêts, lancer un agent de programmation dessus et publier des demandes de fusion ou de tirage en brouillon que des personnes relisent. Seuls les administrateurs ajoutent des projets, et ADORE ne fusionne jamais.


Une vérification actuelle est transmise au projet créé. Les prérequis non contrôlés restent partiels ; une modification de configuration rend le résultat périmé. Si le contrôle expire, relancez-le.


Une connexion CLI externe réussie reste partielle car elle peut changer hors d’ADORE sans modification observable. Connectez l’accès au dépôt et vérifiez à nouveau pour lier les identifiants du projet.

## Azure DevOps Services {#azure-devops}

Choisissez Azure DevOps Services pour Azure Repos et Boards dans le cloud ; Server n’est pas pris en charge. Lisez l’URL du dépôt, confirmez **URL de l’organisation**, **Projet Azure**, nom du dépôt et branche cible, puis indiquez le **Chemin de zone des Work Items** exact réservé au dépôt, par exemple `Payments\Backend`. Les sous-zones sont exclues. L’administrateur installe Azure CLI et son extension officielle et gère la connexion sans interaction du compte de service ADORE en externe ; ne saisissez jamais de jeton dans les paramètres. L’accès Git est séparé. Les imports utilisent le même périmètre. Révisez, vérifiez les prérequis et créez le projet arrêté avant d’activer la prise en charge.

## Avant de commencer {#before-you-start}

Préparez ces éléments :

- L’adresse du dépôt (https ou ssh) que le compte du serveur ADORE peut lire. ADORE le clone dans son propre dossier à la création du projet.
- Un compte GitLab, GitHub, Gitea ou Azure DevOps Services qui peut lire et mettre à jour les tickets et créer des revues en brouillon.
- Les noms des étiquettes de disponibilité et d’approbation. Une personne ajoute l’étiquette de disponibilité pour rendre un ticket éligible ; voir [Tickets et prise en charge automatique](/help/tickets#labels).
- L’identifiant du modèle Pi et, pour les conteneurs, un service Docker ou Podman actif. L’image commune par défaut est préparée automatiquement à l’import ; les images personnalisées doivent déjà exister dans ce service. Voir [Exécuteurs et modèles](/help/executors).

## Inscrire un nouveau projet {#add-project}

Les indications sous **URL du dépôt** expliquent l’adresse et l’action **Lire le dépôt**. L’aide sur l’identité décrit l’identifiant fixe du projet et le **Nom affiché** modifiable.

Choisissez **Inscrire un nouveau projet** dans [Projets](/projects). L’assistant guidé commence par Dépôt et identité et comporte six étapes, et la modification d’une réponse rend périmées les validations et vérifications précédentes.

Lorsqu’il ne reste aucun projet, Vue d’ensemble et Projets proposent **Inscrire un nouveau projet** et **Importer la configuration brute** aux administrateurs. La suppression du dernier projet vous ramène à Projets, où ces deux actions restent disponibles.

| Étape | Ce qui est demandé |
|---|---|
| Dépôt et identité | **URL du dépôt** et **Lire le dépôt** : ADORE remplit **Forge**, **Dépôt**, **Gitea tea login**, **Branche cible** et l’identifiant du projet, à confirmer, et propose un **Chemin du clone local** modifiable. **Continuer** reste désactivé tant que le dépôt n’a pas été lu. **Nom affiché** reprend le nom du dépôt ; **Description** est facultative. |
| Accès IA | Choisissez le **Fournisseur**, le **Modèle**, l’**Effort de raisonnement** et, si nécessaire, les détails du point de terminaison. Pour un fournisseur à clé API, l’étape nomme la clé à enregistrer dans Paramètres après la création. Pour **Abonnement ChatGPT**, elle affiche la [connexion ChatGPT](/help/executors#chatgpt) du serveur ; la connexion y est facultative et ne bloque jamais **Continuer**. |
| Environnement | Choisissez **Exécution**, le moteur et l’image pour un conteneur. Pour **Installé sur le serveur**, seuls le compte du système d’exploitation et le **PATH des outils du projet** facultatif sont affichés. Les noms d’identifiants supplémentaires sont facultatifs. |
| Éligibilité, relecteurs et limites | **Label prêt**, **Label d'approbation**, **Réviseurs (séparés par des virgules)** facultatifs et quatre limites par tâche : lancements de l’exécuteur, secondes actives, coût déclaré en USD et fichiers modifiés. Un plafond de coût à 0 désactive ce plafond ; cela ne signifie pas gratuit. |
| Vérification | L’ouverture de cette étape contrôle automatiquement la configuration, les dossiers du serveur, Git et l’accès à la forge. **Revérifier l'environnement** relance ces contrôles. **Workflow** indique séparément le workflow observé du dépôt sans bloquer l’inscription. En exécution sur le serveur, **Pi sur le serveur** indique les échecs locaux, dont les versions incompatibles de Node. En conteneur, le contrôle teste le moteur et Pi dans l’image locale. Rien n’est publié. **Continuer** ouvre la révision une fois la configuration valide. |
| Révision et création | Affiche le candidat exact et les emplacements sur le serveur, ainsi qu’une liste repliée **Paramètres laissés par défaut** avec la valeur par défaut de chaque autre paramètre (en lecture seule ; modifiez-les dans Paramètres après la création). **Modifier** revient à une étape. **Créer avec prise de tickets arrêtée** clone d’abord le dépôt (depuis une URL), vérifie la branche cible, puis enregistre le projet et, sauf si vous décochez **Créer les étiquettes ADORE dans le dépôt**, crée les étiquettes ADORE manquantes et en affiche le résultat ; **Ouvrir le projet** suit. |

Pour l’exécution locale native, choisissez **Exécution → Installé sur le serveur**. Les configurations de conteneur spécialisées passent par la méthode TOML serveur avancée ci-dessous.

Choisissez **Installé sur le serveur** pour utiliser le Pi géré par ADORE sous le compte système actuel. Le **PATH des outils du projet** facultatif sélectionne leurs dossiers. Voir [Installer Pi sur le serveur](/help/executors#installed-executors).

**Emplacement automatique** conserve le chemin proposé pour le clone. Choisissez **Emplacement personnalisé** puis **Choisir un dossier…** pour parcourir les dossiers de l’hôte ADORE. Un clic sélectionne une ligne ; un double-clic ou Entrée ouvre le dossier. Utilisez Retour ou Dossier parent, puis **Sélectionner le dossier** pour confirmer exactement le dossier existant. Saisissez une nouvelle destination dans le champ du clone du formulaire principal. Le sélecteur ne crée rien ; liens et chemins réseau sont refusés. **Annuler** conserve le brouillon. Un chemin saisi pendant le chargement des dossiers reste dans la barre d’adresse.

**Branche cible** liste les branches distantes de GitHub, GitLab et Gitea, y compris les instances privées. La branche par défaut du dépôt est sélectionnée et marquée **par défaut**. Choisissez une autre branche si nécessaire. **Lire le dépôt** actualise la liste et conserve un choix explicite tant que la branche existe. Changer l’URL efface les anciens choix. Sans branche par défaut, choisissez-en une ; sans branches, ajoutez-en une au dépôt et relisez-le. L’accès Git du compte ADORE est utilisé ; un type de forge inconnu reste à sélectionner manuellement.

## Workflows du dépôt {#workflows}

À la confirmation d’une inscription guidée ou d’un import de configuration, ADORE prépare les images communes d’exécution et de proxy manquantes avant d’enregistrer le projet. La progression indique l’étape actuelle ; la première préparation peut prendre plusieurs minutes et nécessite Internet sur le serveur. Les imports suivants réutilisent les images. En cas d’échec, réessayez l’import sans ressaisir les mêmes réponses. Les imports natifs ignorent cette préparation. Les images personnalisées restent à la charge de l’administrateur.

**AEGIS / Direct**. L’agent découvre et exécute les contrôles selon les instructions du dépôt. Avec AEGIS, il suit les étapes enregistrées ; sinon il implémente directement le ticket. ADORE observe le progrès et le journal, enregistre le candidat et demande une approbation humaine. Il ne relance pas les tests du dépôt ni les contrôles AEGIS stricts.

## Importer la configuration brute {#import-project}

Dans [Projets](/projects), choisissez **Importer la configuration brute** et sélectionnez un ZIP exporté ou un fichier UTF-8 `config.toml` dans la boîte de dialogue. ADORE vérifie automatiquement le fichier, les chemins du serveur, le dossier d’état et les secrets en clair. Corrigez les problèmes signalés dans le fichier et sélectionnez-le à nouveau. Choisissez **Importer** après la validation. Le nouveau projet démarre avec la surveillance en pause et conserve les octets exacts de la configuration. Seules les clés de configuration actuelles sont acceptées. Supprimez chaque clé non prise en charge indiquée par la validation ; ADORE ne modifie pas le fichier.

Sélectionnez directement le ZIP exporté complet : la configuration et les définitions d’image sont importées ensemble. ADORE vérifie aussi le graphe des sources, la correspondance de l’image et les définitions existantes. Une autre définition utilisant déjà le nom de l’image racine est refusée. Les fichiers TOML sont limités à 512 Kio et les ZIP à 18 Mio. Utilisez le fichier Compose inclus pour construire les images séparément sur le serveur cible. Voir [Paramètres → Exporter la configuration brute](/help/settings#toml).


Un nouveau projet démarre avec la surveillance arrêtée. Les développeurs le voient une fois qu’un administrateur leur donne accès dans son onglet **Accès**. Dans l’onglet **Résumé** :

Le résumé affiche aussi la limite parallèle, les places libres et les tâches en file dans des rectangles compacts avec les informations opérationnelles.

Paramètres, Statistiques, Historique et Accès ne répètent pas le panneau de capacité du projet.

1. Choisissez **Accès au dépôt**. Saisissez l’adresse du serveur de la forge et un jeton d’accès créé sur la forge, puis **Vérifier et connecter**. Cela confirme le compte et l’accès en lecture au dépôt. Le jeton reste sur le serveur, jamais dans le navigateur. Vous pouvez aussi connecter l’outil de la forge sous le compte de service d’ADORE.
2. Choisissez **Vérifier les prérequis de l’hôte**. Le détail couvre Git, l’outil de commande du dépôt, la connexion au dépôt, le moteur de conteneur, Pi dans l’image, ainsi que la connexion ChatGPT du serveur pour un abonnement ChatGPT, l’image du proxy réseau quand l’[accès Internet](/help/executors#internet) est désactivé et la clé de recherche web quand Brave ou Tavily en demande une. Pour un projet exécuté directement sur le serveur, **Exécution locale** remplace les lignes du moteur de conteneur et de l’image : elle vérifie la version compatible de Node, Pi géré par ADORE et les identifiants du fournisseur. La ligne **Workflow** identifie séparément le workflow sans exécuter AEGIS. Ce n’est pas une tâche complète et cela ne prouve pas l’autorisation de poussée.
3. Lancez **Tester la connexion IA** dans Paramètres, comme décrit dans [Exécuteurs et modèles](/help/executors#test-connection).
4. Choisissez **Activer la surveillance**. La tuile Surveillance passe de En pause à Active et ADORE commence à prendre en charge les tickets qui portent l’étiquette de disponibilité. **Suspendre la surveillance** arrête les nouvelles prises en charge mais n’interrompt pas une tâche en cours.

## Archiver, restaurer et supprimer {#lifecycle}

L’archivage et la suppression exigent la fin de l’exécution et du nettoyage de toutes les tâches, même si leur état indique déjà une fin. Les ressources sans propriété prouvée sont conservées pour inspection.

Les administrateurs trouvent ces boutons dans l’onglet Résumé.

- **Archiver le projet** fonctionne une fois les tâches terminées et les demandes en file traitées. Il conserve les paramètres, l’historique, les statistiques et les enregistrements d’audit, et arrête tout nouveau travail. **Restaurer le projet** le ramène.
- **Supprimer le projet** n’apparaît que pour les projets archivés et demande de saisir le nom du projet. Il supprime les paramètres ADORE du projet, l’historique des tâches, les statistiques, les conteneurs et les worktrees. Il conserve le dépôt et ses branches, les worktrees des tâches confiées à une personne, un dossier d’état de tâche situé hors du répertoire ADORE et la piste d’audit. La suppression est refusée tant que du travail est en file ou inachevé. **Supprimer aussi le clone local** (décoché) supprime aussi le clone créé par ADORE dans son dossier `repos` ; l’option n’apparaît que pour un clone propre du dépôt de ce projet qu’aucun autre projet n’utilise et dont aucun worktree conservé par la suppression n’a encore besoin, sinon la fenêtre indique pourquoi le clone est conservé.

> La suppression est irréversible. Pour ajuster un projet ensuite, voir [Paramètres du projet](/help/settings).

## Connexion Gitea sur cet ordinateur {#gitea-sign-in}

ADORE utilise d’abord la connexion enregistrée du projet. Sinon, il réutilise la configuration tea du compte courant. Si tea signale un compte absent, ADORE vérifie les emplacements standard Windows ou Linux et choisit le compte configuré, un unique compte par défaut ou le seul compte disponible. Plusieurs comptes sans sélection claire exigent une connexion explicite.

La détection respecte `XDG_CONFIG_HOME`. Sous Windows, elle vérifie aussi Local AppData, Roaming AppData et le répertoire personnel `.config` ; sous Linux, le répertoire personnel `.config`. Elle ne parcourt pas les caches privés des applications et ne copie pas les identifiants entre ordinateurs.

1. Ouvrez l’onglet **Résumé** du projet et choisissez **Accès au dépôt**.
2. Indiquez l’origine Gitea, avec son port si nécessaire, dans **Serveur du dépôt**.
3. Créez sur ce serveur un jeton pour le compte autorisé à lire/modifier les tickets et créer des demandes de revue en brouillon, puis saisissez-le dans **Jeton d’accès**.
4. Choisissez **Vérifier et connecter**. Un serveur HTTP exige la confirmation affichée. Un échec préserve la connexion enregistrée.
5. Contrôlez à nouveau les prérequis de l’hôte. Les identifiants Git clone/push sont configurés séparément.

Sur un autre ordinateur, préparez sa propre connexion CLI ou utilisez ce formulaire. L’archive de livraison ne contient aucun jeton utilisateur.

## Choisir le workflow {#workflow-choice}

**Sans AEGIS** remplace uniquement les instructions du dépôt imposant les procédures AEGIS. Les autres règles de code, de licence et de vérification restent applicables. Les fichiers AEGIS installés restent intacts. Direct utilise Implémentation, Validation et Terminée ; les vérifications sont rapportées par l’agent. Les étapes AEGIS décrites ici concernent **Avec AEGIS**.
