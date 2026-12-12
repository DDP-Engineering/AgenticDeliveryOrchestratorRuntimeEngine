# Tickets et prise en charge automatique

ADORE prend en charge les tickets de votre dépôt sur la forge (GitHub, GitLab, Gitea ou Azure DevOps Services) lorsqu’ils portent les bonnes étiquettes, et vous pouvez aussi en démarrer un à la main. Cet article couvre les étiquettes, l’éligibilité et la vue Tickets.


Les tickets portant le label de type épopée configuré ne sont ni sélectionnés ni démarrés. Démarrer reste disponible pour les tickets éligibles quand la surveillance est en pause.

Le démarrage est confirmé après l’enregistrement durable et la prise en charge de la tâche. Celle-ci garde sa propre progression et son résultat. Une commande en attente ou en cours ne confirme pas son admission. L’annulation est confirmée uniquement après l’arrêt de la tâche avec un résultat enregistré. La mise en attente ou un signal d’arrêt ne confirme pas l’annulation. Si le résultat est incertain, vérifiez la tâche avant de réessayer.

Chaque projet apparaît dès réception de ses tickets. Chaque commande a son propre suivi.

## Comment fonctionne la prise en charge {#how-pickup-works}

Chaque projet a un état de **Surveillance**, affiché comme **Active** ou **En pause** dans le tableau Projets et dans l’onglet Résumé du projet. Tant que la surveillance est Active, ADORE interroge le dépôt à intervalle régulier pour trouver des tickets prêts (60 secondes par défaut ; voir **Intervalle de scrutation (secondes)** dans [Paramètres du projet](/help/settings)). Il prend en premier le ticket éligible de plus haute priorité (P1, puis P2, puis P3), puis le plus petit numéro, et fait avancer les tâches jusqu’à la limite parallèle du projet.

Un administrateur peut utiliser **Suspendre la surveillance** et **Activer la surveillance** dans l’onglet Résumé du projet. Une surveillance en pause arrête les prises en charge automatiques ; les tâches en cours continuent.

Dès qu’un ticket est éligible, ADORE récupère la branche cible et démarre depuis ce commit. En mode auto, il vérifie la compatibilité d’AEGIS à ce commit ou choisit Direct si AEGIS est absent. Le redémarrage vérifie la cible avant le nettoyage. `workflow.mode = "direct"` ignore AEGIS. Démarrer choisit explicitement le workflow. L’agent réalise les vérifications du dépôt dans les deux cas ; ADORE conserve les contrôles d’approbation et de publication. Voir [Workflows du dépôt](/help/projects#workflows).

## Work Items Azure et labels PR {#azure-tags}

Pour Azure DevOps Services, seuls le projet exact et le chemin de zone réservé au dépôt sont éligibles. Types autorisés et états terminaux suivent les paramètres du processus ; les sous-zones sont exclues. Description HTML et critères d’acceptation deviennent du texte lisible. La priorité native est informative : les tags configurés commandent classement et préparation. Prêt, attente/exclusion, état, réponse et approbation du candidat sont des tags de Work Item. La révision est un label PR distinct, à poser sur la Pull Request, pas sur le Work Item. L’assistant des labels vérifie l’accès et les noms disponibles à l’attachement, pas un catalogue de dépôt. Il ne crée aucun Work Item ou PR fictif et préserve les tags humains sans rapport.

## Créer d’abord les étiquettes {#labels}

GitHub et Gitea rejettent un nom d’étiquette inconnu : une étiquette manquante fait donc échouer les mises à jour d’état. Toutes les étiquettes ci-dessous doivent exister dans le dépôt de la forge avant la première exécution. ADORE crée celles qui manquent à l’ajout d’un projet (**Créer les étiquettes ADORE dans le dépôt**, cochée par défaut dans Révision et création) ou quand vous appuyez sur **Créer les étiquettes manquantes** dans Paramètres → Dépôt ; il ne modifie ni ne supprime jamais les étiquettes existantes et indique ce qu’il a créé, ce qui existait déjà et ce qui a échoué (par exemple si le compte forge du serveur ne peut pas créer d’étiquettes). Les noms sont des valeurs par défaut ; ne renommez une étiquette qu’avec son paramètre de projet.

| Étiquette | Rôle |
|---|---|
| `agent-ready` | Vous l’ajoutez pour proposer un ticket à la prise en charge. ADORE la remplace par l’étiquette de travail au démarrage de la tâche. |
| `agent-working` | ADORE la pose pendant qu’il travaille, publie et attend votre approbation. |
| `agent-clarify` | ADORE la pose lorsqu’il a posé une question et attend une réponse. |
| `agent-answered` | Vous l’ajoutez après avoir répondu à une question. |
| `agent-mr` | ADORE la pose après avoir publié la MR/PR, pendant qu’il attend la revue humaine. |
| `agent-failed` | ADORE la pose lorsqu’une tâche échoue. |
| `agent-done` | ADORE la pose après qu’une personne a fusionné la MR/PR. |
| `agent-approved` | Vous l’ajoutez sur le ticket pour approuver la publication du candidat présenté. |
| `agent-revise` | Un relecteur l’ajoute sur la MR/PR pour demander un tour de révision. |

À chaque mise à jour d’état, ADORE retire les étiquettes de cycle de vie qu’il n’applique pas ; toutes doivent donc exister. Ajouter à la main une étiquette d’état ne modifie pas la tâche.

## Ce qui rend un ticket éligible {#eligible-tickets}

Un ticket n’est pris en charge que si toutes les règles sont satisfaites. Elles sont vérifiées dans cet ordre :

1. Le ticket est ouvert.
2. Il porte l’étiquette de disponibilité (`agent-ready`).
3. Il ne porte pas l’étiquette de blocage (`agent-hold`). Retirer l’étiquette de blocage rend de nouveau le ticket éligible.
4. Il ne porte pas l’étiquette d’exclusion (`no-agent`, paramètre **Étiquette d’exclusion de la prise en charge**). Elle l’emporte sur l’étiquette de disponibilité. La retirer rétablit l’éligibilité ; l’ajouter n’arrête pas une tâche déjà démarrée.
5. ADORE n’a pas encore de tâche pour ce ticket.
6. Il porte une étiquette de priorité : `P1`, `P2` ou `P3`. **Exiger une étiquette de priorité sur le ticket** est activé par défaut.
7. Si **Exiger des critères d’acceptation sur le ticket** est activé, la description contient les mots acceptance criteria (sans distinction de casse) ou un élément de tâche non coché, `- [ ]`. Cette vérification est désactivée par défaut.

Des étiquettes facultatives orientent la tâche : `bug` ou `fix` donne une tâche de correction, `change` une tâche de modification, et tout autre ticket une tâche de fonctionnalité.

## Examiner et démarrer les tickets {#tickets-view}

Utilisez **Tickets** dans la barre latérale pour tous les projets autorisés ou un seul, ou l’onglet **Tickets** distinct du projet. Les deux lisent automatiquement à l’ouverture ; la page globale relit après un changement de périmètre. **Lire les tickets** reste l’actualisation manuelle. Travaux conserve recherche, filtres et pagination.

Cliquez sur Numéro, Projet, Titre, Étiquettes ou Statut pour trier par ordre croissant ; cliquez à nouveau sur la colonne active pour inverser l’ordre. Projet apparaît seulement avec plusieurs projets. Le tri porte sur tous les tickets chargés avant pagination, revient à la première page et reste choisi après Lire les tickets. Les mêmes commandes existent dans l’onglet Tickets du projet.

La page lit jusqu’à 500 tickets ouverts. Au-delà de 10 tickets, ils s’affichent page par page : choisissez 10, 25, 50 ou Tout dans **Lignes par page** et naviguez avec **Précédent** et **Suivant** ; le numéro de page et le nombre de pages sont indiqués. Chaque ligne affiche le numéro dans une colonne étroite, à côté du titre, des étiquettes, de l’état et des actions. L’état nomme ce qui bloque un ticket :

| État | Signification |
|---|---|
| Prêt à démarrer | Toutes les règles sont satisfaites. |
| Étiquette ... manquante | L’étiquette de disponibilité est absente. |
| En attente ou Exclu d’ADORE | L’étiquette de blocage ou d’exclusion est présente. |
| Étiquette de priorité manquante | Aucune étiquette de priorité. |
| Critères d’acceptation manquants | Le texte requis est introuvable. |
| A une tâche ou Tâche : ... | ADORE a déjà une tâche ; son état est affiché. |
| Non ouvert | Le ticket est fermé. |

**Démarrer** met une tâche en file ; le worker applique toujours les contrôles habituels. Si le ticket n’a pas l’étiquette de disponibilité ou de priorité, ADORE vous demande de confirmer, vous laisse choisir une priorité, et **Ajouter les étiquettes et démarrer** les ajoute d’abord dans le dépôt. Démarrer n’est pas disponible pour les tickets fermés, bloqués ou exclus, les tickets sans les critères d’acceptation requis et les tickets qui ont une tâche. **Relancer** remplace Démarrer lorsque la tâche a échoué. **Arrêter** demande une confirmation, annule une tâche inachevée et retire l’étiquette de disponibilité pour que la surveillance ne reprenne pas le ticket. **Détails** affiche la description et les commentaires.

**Démarrer** lance manuellement le seul ticket sélectionné, même avec la **Surveillance** **En pause**, et laisse la surveillance en pause. Capacité, workflow du dépôt, éligibilité, verrou du conducteur et approbations restent vérifiés. Une opération échouée affiche sa raison précise ; si le résultat est invalide ou incertain, consultez les journaux de l’hôte avant de réessayer.

Sur ordinateur, Démarrer ou Relancer, Arrêter et Détails ou Masquer les détails restent sur une ligne, alignés à droite avec l’en-tête Actions. Sur les écrans étroits, les boutons peuvent passer à la ligne pour rester dans la page.

## Lire descriptions et commentaires {#reading-bodies}

**Détails** ouvre par défaut descriptions et commentaires en Markdown **Rendu**. Titres, emphase, code, listes imbriquées, tâches en lecture seule, citations, tableaux et liens sont mis en forme ; une description vide conserve **Aucune description.**

Utilisez **Affichage du contenu** à droite du titre **Description**, avec le libellé et le sélecteur sur une ligne pour choisir **Rendu** ou **Source Markdown** pour toutes les descriptions et tous les commentaires ouverts. La source montre le texte exact reçu du dépôt, espaces et sauts de ligne compris. Votre compte conserve un choix enregistré entre projets, rechargements et navigateurs ; un autre navigateur connecté le lit à sa prochaine connexion ou au rechargement. Si l’enregistrement échoue, une erreur apparaît et le dernier mode enregistré revient ; choisissez à nouveau pour réessayer.

Le HTML reste du texte visible, jamais du contenu exécutable. Seuls les liens absolus http, https et mailto sont cliquables et s’ouvrent séparément. Les images ne se chargent jamais automatiquement : **Image non chargée** et le texte alternatif éventuel les remplacent. Code, source et tableaux larges défilent dans leurs propres zones, accessibles au clavier. Les cases de tâches ne modifient pas le ticket.

## Liste de contrôle pour un premier ticket {#checklist}

1. Créez les neuf étiquettes dans le dépôt de la forge.
2. Pour la prise en charge automatique, vérifiez la surveillance Active ; pour Démarrer manuellement, elle peut rester En pause.
3. Rédigez un titre clair et une description avec des critères d’acceptation.
4. Ajoutez une étiquette de priorité et, si vous le souhaitez, `bug`, `fix` ou `change`.
5. Ajoutez `agent-ready` en dernier.
6. Attendez la prochaine vérification, ou appuyez sur **Lire les tickets** puis **Démarrer**.
7. Suivez la tâche dans [Cycle de vie d’une tâche](/help/jobs). Les termes sont dans le [Glossaire](/help/glossary).

## Choisir le workflow {#workflow-choice}

Dans **Actions du travail**, choisissez **Abandonner et redémarrer avec AEGIS** ou **Abandonner et redémarrer sans AEGIS** pour un nouveau travail, puis acceptez la courte confirmation du navigateur qui supprime le travail existant. AEGIS absent désactive son action. Tickets conserve le sélecteur **Workflow** avant **Démarrer**. Réessayer, la continuation et les corrections de revue conservent le workflow enregistré et la même conversation Pi.

Dans Tickets, Workflow, Priorité si nécessaire, Ajouter les étiquettes et démarrer et Annuler partagent une ligne compacte sur grand écran et passent à la ligne sur petit écran.

## Redémarrer les travaux annulés {#restart-cancelled}

Un ticket annulé propose **Redémarrer le travail**. Sélectionnez le workflow dans la ligne de confirmation compacte et confirmez une nouvelle exécution. L’historique annulé reste accessible ; capacité, admissibilité et autorisation restent contrôlées.

Consultez [Redémarrer les travaux annulés](/help/jobs#restart-cancelled) pour la navigation historique et le nettoyage explicite.
