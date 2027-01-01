"""What the chat says without the LLM: the fixed sentences (English, French), the figures as the LLM reads them
(compact, the unusual first), and as a person reads them (the answer shown while the LLM writes, and kept when it does
not answer)."""

from __future__ import annotations

import datetime as dt
import re
import traceback
from dataclasses import replace
from typing import Any, Iterable

from supagent.knowledge.words import norm
from supagent.light import NAMES
from supagent.light.reading import NAMELESS, ODD, RANK, Line, Reading, _short, back, better, first_of, how_far, human, said_by
from supagent.light.window import Window

FRENCH = re.compile(r"[àâçéèêëîïôûùœ]|\b(?:le|la|les|des|du|est|sont|quel|quelle|quels|quelles|combien|pour|avec|sur|dans|une?|"
                    r"que|qui|quoi|sais|peux|aux|par|pas|ont|entre|montre|donne|moi|etat|bonjour|salut|merci|tableaux?|pourquoi|comment|hier|jour|semaine|cette|ce|aujourd'?hui|"
                    r"y a|il y|des|mes|nos|rapport|fais|envoie|analyser|analysez|"
                    r"ces|cet|leurs?|sans|sauf|seulement|plus|moins|au|en|tous|toute?s?|maintenant|encore|mois|ann[e\u00e9]e|trimestre|jours|semaines|moyen(?:ne)?s?|"
                    r"depuis|matin|soir|nuit|derni[eè]re?s?|heures?|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|panne|souci|probl[eè]me|"
                    r"ouverte?s|ferm[eé]e?s?|[eé]chou[eé]e?s?|termin[eé]e?s?|bloqu[eé]e?s?|r[eé]solue?s?|serveurs?|erreurs?|transferts?|t[aâ]ches?|traitements?|fichiers?|m[eé]moire|disques?|moyenne)\b", re.I)
ENGLISH = re.compile(r"\b(?:the|is|are|what|which|how|many|much|show|give|me|for|with|and|any|why|when|yesterday|today|last|of|"
                     r"dashboards?|please|does|did|do|was|were|every|send|tell|hi|hello|thanks|"
                     r"by|this|that|these|those|month|year|quarter|days?|than|between|from|only|without|except|average|highest|lowest|most|least|worst|now|still|should|you|who|where|"
                     r"since|morning|evening|night|hours?|week|monday|tuesday|wednesday|thursday|friday|saturday|sunday|wrong|trouble)\b", re.I)

TEXTS: dict[str, tuple[str, str]] = {
    "help": ("I read your metrics, your indices and your dashboards, and tell you what is unusual. Ask me for example:",
             "Je lis vos métriques, vos index et vos tableaux de bord, et je dis ce qui est inhabituel. Par exemple :"),
    "no_up": ("No `up` metric is known for it: this is what is measured there.", "Aucune m\u00e9trique `up` n\u2019est connue pour lui : voici ce qui y est mesur\u00e9."),
    "of_which": ("**{what}: which figure do you want?** For example:", "**{what} : quel chiffre voulez-vous ?** Par exemple :"),
    "which_figure": ("**\u201c{what}\u201d: of what?** Say the figure and the thing, a few words are enough. For example:", "**\u00ab {what} \u00bb : de quoi ?** Dites le chiffre et la chose, quelques mots suffisent. Par exemple :"),
    "thanks": ("You're welcome.", "Avec plaisir."),
    "boards": ("{n} dashboards you can ask about:", "{n} tableaux de bord que vous pouvez interroger :"),
    "more_boards": ("…and {n} more. Name one, or a word of its title.", "…et {n} autres. Citez-en un, ou un mot de son titre."),
    "no_boards": ("No dashboard is known yet. An administrator can press **Refresh the dashboards** in AI agent settings, or "
                  "check that Superset, Grafana or Kibana is switched on there.",
                  "Aucun tableau de bord n'est encore connu. Un administrateur peut appuyer sur **Refresh the dashboards** dans "
                  "les réglages de l'agent, ou vérifier que Superset, Grafana ou Kibana y est activé."),
    "which": ("Several match. Which one?", "Plusieurs correspondent. Lequel ?"),
    "nothing": ("I found nothing here about **{what}**.", "Je n'ai rien trouvé ici sur **{what}**."),
    "still_nothing": ("This is still about **{what}**, and I found nothing of it here: there is nothing to look at more closely.", "Il s'agit toujours de **{what}**, et je n'en ai rien trouvé ici : il n'y a rien à regarder de plus près."),
    "which_word": ("I do not know **\u201c{what}\u201d** here. What do you mean?", "Je ne connais pas **\u00ab {what} \u00bb** ici. Que voulez-vous dire ?"),
    "in_short": ("**{name}** is the beginning or a part of {n} names here. Which one do you mean?", "**{name}** est le d\u00e9but ou une partie de {n} noms ici. Lequel voulez-vous dire ?"),
    "as_chart": ("Asked as the chart **{title}** asks: {index}{how}.", "Demand\u00e9 comme le graphique **{title}** : {index}{how}."),
    "as_chart_by": (", by {by}", ", par {by}"),
    "closed_index": ("**{name}** is an index of a database that you may not query in Superset.\n\nFor the administrator: give the role of this user the access to it.",
                     "**{name}** est un index d\u2019une base que vous ne pouvez pas interroger dans Superset.\n\nPour l\u2019administrateur : donnez au r\u00f4le de cet utilisateur l\u2019acc\u00e8s \u00e0 cette base."),
    "no_state": ("**Nothing is \u201c{what}\u201d in {name}**: its {field} says {some}. Which one do you mean?", "**Rien n\u2019est \u00ab {what} \u00bb dans {name}** : son {field} dit {some}. Lequel voulez-vous dire ?"),
    "which_source": ("**\u201c{what}\u201d** can be {n} things here. Which one do you mean?", "**\u00ab {what} \u00bb** peut \u00eatre {n} choses ici. Laquelle voulez-vous dire ?"),
    "machines": ("**{name}** is {n} servers here. Which one?", "**{name}** : {n} serveurs portent ce nom ici. Lequel ?"),
    "or_say": ("Or say it in other words. I will remember it.", "Ou dites-le autrement. Je m'en souviendrai."),
    "read_word": ("**\u201c{what}\u201d** was read as **{name}**.", "**\u00ab {what} \u00bb** a \u00e9t\u00e9 lu comme **{name}**."),
    "teach_it": ("If one of your sources holds it, write where on the *Teach* page: it is known from then on.", "Si une de vos sources l'a, écrivez où dans la page *Teach* : ce sera su ensuite."),
    "no_server_like": ("Nothing that I read has a name written as **`{what}`**. A star stands for anything: `srv-*`.", "Rien de ce que je lis n\u2019a un nom \u00e9crit comme **`{what}`**. Une \u00e9toile remplace n\u2019importe quoi : `srv-*`."),
    "in_all": (" (**{n}** in all)", " (**{n}** en tout)"),
    "by_what": ("What should I show by **{by}**?", "Que dois-je montrer par **{by}** ?"),
    "too_many_like": ("**`{what}`** is {n} names, too many to ask one by one. With a star I ask all of them at once: `{stars}`?", "**`{what}`** correspond \u00e0 {n} noms, trop pour les demander un par un. Avec une \u00e9toile je les demande tous : `{stars}` ?"),
    "unread_names": ("I cannot read **`{what}`** as names. I read `srv-*`, `srv-0[1-3]`, `srv-(a|b)`, `srv-\\d+` and `srv-1|srv-2`.", "Je ne sais pas lire **`{what}`** comme des noms. Je lis `srv-*`, `srv-0[1-3]`, `srv-(a|b)`, `srv-\\d+` et `srv-1|srv-2`."),
    "no_such": ("**No {kind} is named {name}.** Which one do you mean: {near}?", "**{name} : aucun nom de ce type ({kind}).** Lequel voulez-vous dire : {near} ?"),
    "passing": ("A record keeps the status {what} only for a while: it is not compared with the weeks before, whose records have left it.",
                "Un enregistrement ne garde le statut {what} qu\u2019un temps : il n\u2019est pas compar\u00e9 aux semaines pr\u00e9c\u00e9dentes, dont les enregistrements l\u2019ont quitt\u00e9."),
    "no_figure": ("No figure was named, so this is of the {what}. Name another one to see it: its duration, its number.", "Aucun chiffre n\u2019a \u00e9t\u00e9 nomm\u00e9 : ceci porte sur {what}. Nommez-en un autre pour le voir : la dur\u00e9e, le nombre."),
    "rate_of": ("{what}, part of all", "{what}, part du total"),
    "closest": ("The closest names:", "Les noms les plus proches :"),
    "not_measured": ("**Nothing measures it here** ({what}): it is read from {names}, and no source has one of them.\nWhen an exporter gives it, it is found at the next learning.",
                     "**Rien ne le mesure ici** ({what}) : cela se lit dans {names}, et aucune source n\u2019en a.\nD\u00e8s qu\u2019un exporter le donne, il est trouv\u00e9 au prochain apprentissage."),
    "not_measured_too": ("**{what}**: nothing measures it here (it is read from {names}).", "**{what}** : rien ne le mesure ici (cela se lit dans {names})."),
    "try_list": ("Ask \"which dashboards do you know?\" for the list.", "Demandez « quels tableaux de bord connais-tu ? » pour la liste."),
    "write": ("**I only read**: nothing is created, changed, stopped or deleted from here. I can say what is wrong, check a figure or analyse a dashboard.",
              "**Je ne fais que lire** : rien n'est créé, modifié, arrêté ni supprimé d'ici. Je peux dire ce qui ne va pas, vérifier un chiffre ou analyser un tableau de bord."),
    "status_none": ("Which dashboards show the state of production? Name one here, or an administrator can choose them once in "
                    "AI agent settings (Production dashboards).",
                    "Quels tableaux de bord montrent l'état de la production ? Citez-en un ici, ou un administrateur peut les "
                    "choisir une fois dans les réglages de l'agent (Production dashboards)."),
    "some_normal": ("**{lost} figures could not be read**; nothing unusual on the {n} that could", "**{lost} chiffres n'ont pas pu être lus** ; rien d'inhabituel sur les {n} autres"),
    "all_normal": ("**All normal**: {n} figures read, none unusual", "**Tout est normal** : {n} chiffres lus, aucun inhabituel"),
    "not_compared": ("not compared with the usual: its server was too slow for it", "non compar\u00e9 \u00e0 l\u2019habituel : son serveur \u00e9tait trop lent"),
    "rest_normal": ("Only this could be read, and nothing in it is unusual", "Seul ceci a pu \u00eatre lu, et rien n\u2019y est inhabituel"),
    "one_normal": ("**Normal**: nothing unusual", "**Normal** : rien d'inhabituel"),
    "uncompared": ("Compared only in part, their history was not read in time: {what}.",
                   "Comparés en partie seulement, leur historique n'a pas été lu à temps : {what}."),
    "so_far": ("**Nothing unusual so far**", "**Rien d'inhabituel pour l'instant**"),
    "on_its": ("**{who}**: the {n} it ran on in the last 30 days (by {where}), with all that runs on them.", "**{who}** : {n} o\u00f9 il a tourn\u00e9 ces 30 derniers jours (selon {where}), avec tout ce qui y tourne."),
    "in_names": ("**{who}**: the servers with this word in their name.", "**{who}** : les serveurs dont le nom contient ce mot."),
    "no_field": ("**Without {what}**: {name} has no field of this name.", "**Sans {what}** : {name} n\u2019a pas de champ de ce nom."),
    "holds": ("**No record has {field} = {value}** in this period. {field} holds: {some}.", "**Aucun enregistrement n\u2019a {field} = {value}** sur cette p\u00e9riode. {field} contient : {some}."),
    "goes_on": ("`{name}` has ended. `{other}` has the same name, but for a sign, and goes on: ask it there?", "`{name}` est termin\u00e9. `{other}` porte le m\u00eame nom, \u00e0 un signe pr\u00e8s, et continue : demander l\u00e0 ?"),
    "holds_now": ("In this period {field} holds: {some}.", "Sur cette p\u00e9riode, {field} contient : {some}."),
    "no_record": ("**No record at all**{what} in this period, whatever its {field}.", "**Aucun enregistrement**{what} sur cette p\u00e9riode, quel que soit {field}."),
    "read_instead": ("Nothing has {was}: read with **{field} = {value}**.", "Rien n\u2019a {was} : lu avec **{field} = {value}**."),
    "and_more": (" and {n} more", " et {n} autres"),
    "held_elsewhere": ("**{name}** has no {what} here. It is only in {some}.", "**{name}** : pas de mesure ici ({what}). Il est seulement dans {some}."),
    "no_right_for": ("**{figure} is measured in {what}, which you may not query** in Superset.\n\nFor the administrator: give the role of this user the access to it (*database access on {what}*).",
                     "**{figure} : mesur\u00e9 dans {what}, que vous ne pouvez pas interroger** dans Superset.\n\nPour l\u2019administrateur : donnez au r\u00f4le de cet utilisateur l\u2019acc\u00e8s \u00e0 cette base (*database access on {what}*)."),
    "no_right_too": ("**{who}: {figures} are in {what}, which you may not query** in Superset. For the administrator: give the role of this user the access to it (*database access on {what}*).",
                     "**{who} : {figures} sont dans {what}, que vous ne pouvez pas interroger** dans Superset. Pour l\u2019administrateur : donnez au r\u00f4le de cet utilisateur l\u2019acc\u00e8s \u00e0 cette base (*database access on {what}*)."),
    "read_in": ("{what} read in `{metric}`: none of the exporters I know has **{name}**, and this metric does.", "{what} lu dans `{metric}` : aucun des exporters que je connais n\u2019a **{name}**, et cette m\u00e9trique l\u2019a."),
    "no_metric_has": ("**No metric has {name}** in the last days: its exporter does not send it, or it has another name there.", "**Aucune m\u00e9trique n\u2019a {name}** ces derniers jours : son exporter ne l\u2019envoie pas, ou il y porte un autre nom."),
    "looked_in": ("I looked in: {what}.", "J\u2019ai cherch\u00e9 dans : {what}."),
    "refused_form": ("Why it was not read: {why}.", "Pourquoi ce n\u2019est pas lu : {why}."),
    "noted_fields": ("Noted for this conversation: *{text}*\n\nWhat do you want to know of it?", "Not\u00e9 pour cette conversation : *{text}*\n\nQue voulez-vous en savoir ?"),
    "not_held": ("**For all, not only {who}**: this source has no {field}.", "**Pour tous, pas seulement {who}** : cette source n\u2019a pas de champ {field}."),
    "whole": ("Not limited to {who}, nothing in {them} says which one it is: {what}.",
              "Sans limite à {who}, rien dans {them} ne dit duquel il s'agit : {what}."),
    "not_limited": ("**{what}**: no source that I read has this name, so these figures are not limited to it.", "**{what}** : aucune source que je lis n'a ce nom, ces chiffres n'y sont donc pas limités."),
    "not_there": ("**Not of {name}**: none of its fields has {what}.", "**Pas de {name}** : aucun de ses champs n\u2019a {what}."),
    "crashed": ("**I could not answer this**: the error is in the agent, not in your question. Ask it with other words, or say the figure and the period.\n\nFor the administrator: {what}; the whole error is in Superset's log.",
                "**Je n\u2019ai pas pu r\u00e9pondre** : l\u2019erreur est dans l\u2019agent, pas dans votre question. Posez-la avec d\u2019autres mots, ou dites le chiffre et la p\u00e9riode.\n\nPour l\u2019administrateur : {what} ; l\u2019erreur enti\u00e8re est dans le journal de Superset."),
    "failed": ("**I could not answer this now**: {why}. Ask again in a moment.\n\nFor the administrator: {what}; the whole error is in Superset's log.",
               "**Je n\u2019ai pas pu r\u00e9pondre pour l\u2019instant** : {why}. Redemandez dans un moment.\n\nPour l\u2019administrateur : {what} ; l\u2019erreur enti\u00e8re est dans le journal de Superset."),
    "has_none": ("**{name}: no {what} here.** Nothing in this source says *{who}*.", "**{name} : pas de {what} ici.** Rien dans cette source ne dit *{who}*."),
    "has_no_name": ("**{name}**: nothing in this source says *{who}*.", "**{name}** : rien dans cette source ne dit *{who}*."),
    "has_these": ("It has: {what}.", "Elle a : {what}."),
    "nobody_out": ("I do not know **{who}**: nothing was taken out of the answer before.", "Je ne connais pas **{who}** : rien n\u2019a \u00e9t\u00e9 retir\u00e9 de la r\u00e9ponse d\u2019avant."),
    "no_share": ("The answer before has no part in %: only one count or one total has. Ask the part of a number of things: *what share of the orders was paid today?*", "La r\u00e9ponse d\u2019avant n\u2019a pas de part en % : seul un nombre ou un total en a une. Demandez la part d\u2019un nombre de choses : *quelle part des commandes a \u00e9t\u00e9 pay\u00e9e aujourd\u2019hui ?*"),
    "one_figure": ("The answer before is one figure: there is nothing to put in order. Split it first: *by application*, *by region*.", "La r\u00e9ponse d\u2019avant est un seul chiffre : il n\u2019y a rien \u00e0 trier. R\u00e9partissez-le d\u2019abord : *par application*, *par r\u00e9gion*."),
    "lost_thread": ("I do not see what **{q}** asks of the answer before (*{what}*). Say the figure, and of what.", "Je ne vois pas ce que **{q}** demande de la r\u00e9ponse d\u2019avant (*{what}*). Dites quel chiffre, et de quoi."),
    "wide": ("Nothing in the last 24 hours: read over the last 7 days.", "Rien dans les derni\u00e8res 24 heures : lu sur les 7 derniers jours."),
    "no_limit": ("**Not limited to \u201c{what}\u201d**: I could not apply this condition, these are all of them.", "**Sans la condition \u00ab {what} \u00bb** : je n'ai pas pu l'appliquer, tout est compt\u00e9."),
    "taught_lost": ("**What the team taught for \u201c{what}\u201d was not used**: {why}. Correct it in Teach.", "**Ce que l'\u00e9quipe a appris pour \u00ab {what} \u00bb n'a pas servi** : {why}. \u00c0 corriger dans Teach."),
    "llm_silent": ("**The LLM did not answer in time**: the metrics and the indices were not asked. Ask again in a moment.",
                   "**Le LLM n'a pas r\u00e9pondu \u00e0 temps** : les m\u00e9triques et les index n'ont pas \u00e9t\u00e9 interrog\u00e9s. Reposez la question dans un moment."),
    "noted": ("Noted for this conversation: **{term}** = {text}. For the whole team, write it in *Teach*.",
              "Not\u00e9 pour cette conversation : **{term}** = {text}. Pour toute l\u2019\u00e9quipe, \u00e9crivez-le dans *Teach*."),
    "noted_always": ("Noted: the next questions of this conversation are read **{text}**, until you say *forget that*.", "Not\u00e9 : les prochaines questions de cette conversation sont lues **{text}**, jusqu\u2019\u00e0 ce que vous disiez *oublie \u00e7a*."),
    "noted_none": ("Forgotten: the next questions are read as you write them.", "Oubli\u00e9 : les prochaines questions sont lues comme vous les \u00e9crivez."),
    "as_said": ("Read as you said: {text}.", "Lu comme vous l\u2019avez dit : {text}."),
    "llm_unasked": ("**The LLM did not answer** ({why}): the metrics and the indices were not asked. Ask again in a moment.",
                    "**Le LLM n\u2019a pas r\u00e9pondu** ({why}) : les m\u00e9triques et les index n\u2019ont pas \u00e9t\u00e9 interrog\u00e9s. Reposez la question dans un moment."),
    "llm_no_form": ("**The LLM answered, but it did not fill in the form that asks the metrics and the indices**: nothing was read.\n\nFor the administrator: *Is it ready?* in the settings tests this form.",
                    "**Le LLM a r\u00e9pondu, mais sans remplir le formulaire qui interroge les m\u00e9triques et les index** : rien n\u2019a \u00e9t\u00e9 lu.\n\nPour l\u2019administrateur : *Is it ready?* dans les r\u00e9glages teste ce formulaire."),
    "no_right": ("**You may not query {what} in Superset**, so the metrics and the indices were not asked.\n\nFor the administrator: give the role of this user the access to these databases (*database access on {what}*).",
                 "**Vous n\u2019avez pas le droit d\u2019interroger {what} dans Superset** : les m\u00e9triques et les index n\u2019ont pas \u00e9t\u00e9 interrog\u00e9s.\n\nPour l\u2019administrateur : donnez au r\u00f4le de cette personne l\u2019acc\u00e8s \u00e0 ces bases (*database access on {what}*)."),
    "not_learned": ("**Nothing is learned yet of {what}**, so the metrics and the indices could not be asked.\n\nFor the administrator: *Learn now* in the settings.",
                    "**Rien n\u2019est encore appris de {what}** : les m\u00e9triques et les index n\u2019ont pas pu \u00eatre interrog\u00e9s.\n\nPour l\u2019administrateur : *Learn now* dans les r\u00e9glages."),
    "no_fit": ("**No metric and no index that I read says \u201c{what}\u201d.** Ask it with other words; if one of your sources holds it, write where on the *Teach* page: it is known from then on.",
               "**Aucune m\u00e9trique et aucun index que je lis ne dit \u00ab {what} \u00bb.** Demandez-le avec d\u2019autres mots ; si une de vos sources l\u2019a, \u00e9crivez o\u00f9 dans la page *Teach* : ce sera su ensuite."),
    "board_offered": ("A dashboard comes near it: one click below.", "Un tableau de bord s\u2019en approche : un clic ci-dessous."),
    "chart_failed": ("**The chart could not be drawn**: the figures are right, and the log of Superset has the reason.", "**Le graphique n\u2019a pas pu \u00eatre trac\u00e9** : les chiffres sont justes, et le journal de Superset dit pourquoi."),
    "no_chart": ("**No chart**: there are not enough values here to draw one.", "**Pas de graphique** : il n\u2019y a pas assez de valeurs ici pour en tracer un."),
    "moved": (", so what is read is {start} to {end}", ", donc ce qui est lu va du {start} au {end}"),
    "chart_of_what": ("A chart of what? Say the figure, and the period.", "Un graphique de quoi ? Dites le chiffre, et la p\u00e9riode."),
    "chart_example": ("a chart of the CPU of the servers over the last 24 hours", "un graphique du CPU des serveurs sur les derni\u00e8res 24 heures"),
    "board_silent": ("**The LLM did not answer in time**: the metrics and the indices were not asked. Ask again in a moment. What the dashboards show of it:",
                     "**Le LLM n'a pas r\u00e9pondu \u00e0 temps** : les m\u00e9triques et les index n'ont pas \u00e9t\u00e9 interrog\u00e9s. Reposez la question dans un moment. Ce que les tableaux de bord en montrent :"),
    "board_instead": ("The metrics and the indices have nothing that fits. What the dashboards show of it:", "Les métriques et les index n'ont rien qui corresponde. Ce que les tableaux de bord en montrent :"),
    "not_all": ("{n} more panels of {what} were not read: name the one you want.", "{n} autres panneaux de {what} n'ont pas été lus : nommez celui qui vous intéresse."),
    "own": ("**No record in the period asked**: these figures are over {when}, and not compared with usual ones: {what}.",
            "**Aucun enregistrement sur la période demandée** : ces chiffres portent sur {when}, sans comparaison : {what}."),
    "method": ("**\"Usual\" is the median of the same hours over the 4 weeks before.**", "**« Habituel » est la médiane des mêmes heures sur les 4 semaines précédentes.**"),
    "method_days": ("**\"Usual\" was the median of the same hours of the days before** (this source keeps less than 3 weeks).",
                    "**« Habituel » était la médiane des mêmes heures des jours précédents** (cette source garde moins de 3 semaines)."),
    "method_last": ("For the last answer ({period}), each figure was compared with the same hours of {when}.", "Pour la dernière réponse ({period}), chaque chiffre a été comparé aux mêmes heures de {when}."),
    "method_rule": ("- The median is the middle value of these periods: one bad week does not move it.\n"
                    "- A figure is called unusual when it is at least {change}% away from the median **and** clearly outside the usual differences from week to week. "
                    "A few events more or less are ignored.\n"
                    "- With fewer than 3 periods of history, nothing is called unusual: the answer says there is not enough history.",
                    "- La médiane est la valeur du milieu de ces périodes : une mauvaise semaine ne la change pas.\n"
                    "- Un chiffre est dit inhabituel quand il s’écarte d’au moins {change} % de la médiane **et** sort nettement des écarts habituels d’une semaine à l’autre. "
                    "Quelques événements de plus ou de moins sont ignorés.\n"
                    "- Avec moins de 3 périodes d’historique, rien n’est dit inhabituel : la réponse dit qu’il manque de l’historique."),
    "method_done": ("Compared this way: {what}.", "Comparés ainsi : {what}."),
    "method_not": ("Not compared: {what}.", "Non comparés : {what}."),
    "method_where": ("Each value and its usual one are in the details of the answer; the dashboard is its source.",
                     "Chaque valeur et son habituelle sont dans les détails de la réponse ; sa source est le tableau de bord."),
    "unknown": ("I do not know **{what}**: no dashboard, no metric, no index and no document of the team that I read names it.",
                "Je ne connais pas **{what}** : aucun tableau de bord, aucune métrique, aucun index et aucun document de l’équipe que je lis ne le nomme."),
    "not_itself": ("**I do not know whether {what} itself answers**: nothing that was learned measures it. What I can say:", "**Je ne sais pas si {what} lui-m\u00eame r\u00e9pond** : rien de ce qui a \u00e9t\u00e9 appris ne le mesure. Ce que je peux dire :"),
    "ask_state": ("How is production?", "Comment va la production ?"), "ask_down": ("Is any server down?", "Y a-t-il un serveur en panne ?"),
    "unknown_data": ("I do not know **{what}**: no dashboard, no metric and no index that I read has this name.",
                     "Je ne connais pas **{what}** : aucun tableau de bord, aucune métrique et aucun index que je lis n’a ce nom."),
    "no_period": ("**The period \u201c{what}\u201d was not understood: this is of the {read}.** Say it with dates: *from 01/09 to 15/09*.",
                  "**La p\u00e9riode \u00ab {what} \u00bb n\u2019a pas \u00e9t\u00e9 comprise : ceci porte sur les {read}.** Dites-la avec des dates : *du 01/09 au 15/09*."),
    "ahead": ("**Nothing is recorded yet for {what}: this is of the {read}.**", "**Rien n\u2019est encore enregistr\u00e9 pour {what} : ceci porte sur les {read}.**"),
    "no_such_day": ("**There is no {what}: this is of the {read}.** Say the period with dates: *from 01/09 to 15/09*.", "**{what} n\u2019existe pas : ceci porte sur les {read}.** Dites la p\u00e9riode avec des dates : *du 01/09 au 15/09*."),
    "not_shown": ("**Not shown: {what}.** This was asked of each record, and no record is read here: ask it of one source or one figure alone.",
                  "**Non affich\u00e9 : {what}.** C\u2019est demand\u00e9 de chaque enregistrement, et aucun n\u2019est lu ici : demandez-le pour une seule source ou un seul chiffre."),
    "typed": ("*Read as: {what}*", "*Lu : {what}*"),
    "named": ("*{what} (the map)*", "*{what} (la carte)*"),
    "unknown_near": ("Names close to it: {what}.", "Noms proches : {what}."),
    "asked_each": (" each", " chacun"),
    "asked_name": ("name", "nom"), "asked_value": ("value", "valeur"),
    "asked_odd": ("unusual", "inhabituel"), "asked_more": ("{n} more in the details.", "{n} de plus dans les détails."),
    "asked_nameless": ("Without a name ({by}): {v}.", "Sans nom ({by}) : {v}."),
    "asked_left": ("{n} others were read, neither unusual nor among the first.", "{n} autres ont été lus, ni inhabituels ni parmi les premiers."),
    "@down": ("**{n} of the {of}** did not answer all the time", "**{n} sur {of}** n\u2019ont pas toujours r\u00e9pondu"), "@down_none": ("**None is down**: the {n} all answered", "**Aucun n\u2019est tomb\u00e9** : les {n} ont r\u00e9pondu"),
    "@down_now": ("**{who}** is down now ({n} of {of})", "**{who}** ne r\u00e9pond plus ({n} sur {of})"), "@down_nows": ("**{who}** are down now ({n} of {of})", "**{who}** ne r\u00e9pondent plus ({n} sur {of})"),
    "@down_first": ("**{who} is down now** ({what}).", "**{who} ne r\u00e9pond plus** ({what})."),
    "@down_more": ("; {n} more did not answer all the time", " ; {n} de plus n\u2019ont pas toujours r\u00e9pondu"), "@down_not": ("**Not down**: {who} answered all the time", "**Pas tomb\u00e9** : {who} a toujours r\u00e9pondu"),
    "@silent": ("**{n} of the {of} exporters did not answer** all the time: {who}", "**{n} exporters sur {of} n\u2019ont pas toujours r\u00e9pondu** : {who}"), "@silent_none": ("**All the exporters answered** ({n})", "**Tous les exporters ont r\u00e9pondu** ({n})"),
    "@failing": ("**{n} of the {of} were in failure**: {who}", "**{n} sur {of} en \u00e9chec** : {who}"), "@failing_none": ("**None is in failure** ({n} read)", "**Aucun n\u2019est en \u00e9chec** ({n} lus)"),
    "@restarted": ("**{n} of the {of}** restarted", "**{n} sur {of}** ont red\u00e9marr\u00e9"), "@restarted_none": ("**None of the {n}** restarted", "**Aucun des {n}** n\u2019a red\u00e9marr\u00e9"),
    "asked_zero_of": ("{what}, {when}: **0**. The source has records of this period, none of them is one.", "{what}, {when} : **0**. La source a des enregistrements de cette p\u00e9riode, aucun n\u2019en est un."),
    "average_of": ("**{v}** on average over the {n} that were read ({what}).", "**{v}** en moyenne sur les {n} lus ({what})."),
    "as_usual": ("**No, this is as usual.**", "**Non, c\u2019est comme d\u2019habitude.**"), "yes_odd": ("**Yes, this is unusual.**", "**Oui, c\u2019est inhabituel.**"),
    "yes_more": ("**Yes, more than usual.**", "**Oui, plus que d\u2019habitude.**"), "yes_less": ("**Yes, less than usual.**", "**Oui, moins que d\u2019habitude.**"),
    "no_more": ("**No, more than usual.**", "**Non, plus que d\u2019habitude.**"), "no_less": ("**No, less than usual.**", "**Non, moins que d\u2019habitude.**"),
    "yes": ("**Yes.**", "**Oui.**"),
    "no": ("**No.**", "**Non.**"),
    "more_bad": ("**Not quite.** {name}: **{v}**, usually {u}.", "**Pas tout \u00e0 fait.** {name} : **{v}**, d\u2019habitude {u}."),
    "is_normal": ("**Yes, this is normal.**", "**Oui, c\u2019est normal.**"), "not_normal": ("**No, this is not normal.**", "**Non, ce n\u2019est pas normal.**"),
    "asked_none_of": ("{what}, {when}: **none**. The source has records of this period, none of them is one.", "{what}, {when} : **aucun**. La source a des enregistrements de cette p\u00e9riode, aucun n\u2019en est un."),
    "asked_blank": ("{what}, {when}: **no value yet**. {n} records are what is asked, none of them has this value.", "{what}, {when} : **pas encore de valeur**. {n} enregistrements correspondent, aucun n\u2019a cette valeur."),
    "asked_nearest": ("The nearest value of {name} is **{v}**.", "La valeur de {name} la plus proche est **{v}**."),
    "asked_zero": ("**None in this period**.", "**Aucun dans cette période**."),
    "undated": ("in all", "en tout"),
    "undated_all": ("a list without dates, as it is now", "une liste sans date, telle qu\u2019elle est maintenant"),
    "undated_some": ("{what}: a list without dates, as it is now", "{what} : une liste sans date, telle qu\u2019elle est maintenant"),
    "days": ("Dates without hours, read by whole days ({when})", "Dates sans heures, lues par jours entiers ({when})"),
    "days_open": ("today is not over: not compared", "la journée n’est pas finie : sans comparaison"),
    "asked_without": ("**{n} of the {of}** without any, {when}: {what}.", "**{n} sur {of}** sans aucun, {when} : {what}."),
    "asked_all_have": ("**All {of} have some**, {when}: the fewest is **{name}**, **{v}**.", "**Les {of} en ont**, {when} : le plus petit nombre est **{name}**, **{v}**."),
    "place first": ("**Yes**: {name} comes first, with **{v}**.", "**Oui** : {name} est en t\u00eate, avec **{v}**."),
    "place": ("**No**: {name} has {v}, number {at} of {n}. **{first}** comes first, with **{top}**.", "**Non** : {name} a {v}, num\u00e9ro {at} sur {n}. **{first}** est en t\u00eate, avec **{top}**."),
    "place none": ("**No**: {name} is not among the {n} that were read.", "**Non** : {name} n\u2019est pas parmi les {n} lus."),
    "asked_none_over": ("**None of the {n}** is {over}: {most} is **{name}**, **{v}**.", "**Aucun des {n}** n\u2019est {over} : {most} est **{name}**, **{v}**."),
    "asked_some_over": ("**{n} of the {of}** are {over}.", "**{n} sur {of}** sont {over}."), "asked_some_over_one": ("**1 of the {of}** is {over}: **{who}**, **{v}**.", "**1 sur {of}** est {over} : **{who}**, **{v}**."),
    "moment_max": ("at the highest moment", "au moment le plus haut"), "moment_min": ("at the lowest moment", "au moment le plus bas"), "most_max": ("highest moment", "au plus haut"), "most_min": ("lowest moment", "au plus bas"),
    "the highest": ("the highest", "le plus haut"), "the lowest": ("the lowest", "le plus bas"),
    "asked_silent": ("**No record at all in this period** in {what}: a 0 here is silence, not calm.", "**Aucun enregistrement sur cette p\u00e9riode** dans {what} : un 0 ici est un silence, pas du calme."),
    "asked_ended": ("The last record known there is of {day}.", "Le dernier enregistrement connu y est du {day}."),
    "asked_unusual": ("**Unusual**: {what}.", "**Inhabituel** : {what}."), "asked_normal": ("Nothing unusual among them.", "Rien d’inhabituel parmi eux."),
    "asked_alone": ("There is not enough history to say what is usual.", "Pas assez d’historique pour dire ce qui est habituel."),
    "in_inventory": ("**{name}** is a server of the inventory of {repo}, in the groups {groups}.", "**{name}** est un serveur de l’inventaire de {repo}, dans les groupes {groups}."),
    "in_inventory_not_read": ("I could not look for it in the metrics and the indices in time: ask again in a moment.",
                              "Je n’ai pas pu le chercher à temps dans les métriques et les index : redemandez dans un instant."),
    "in_data": ("**{name}** is in the data: {what}. No dashboard shows it.", "**{name}** est dans les données : {what}. Aucun tableau de bord ne le montre."),
    "in_metrics": ("Ask one of its metrics by name, for example: {what}.", "Demandez une de ses métriques par son nom, par exemple : {what}."),
    "unknown_so_far": ("I did not find **{what}** among the names I learned, and some sources did not answer in time: ask again in a moment.",
                       "Je n’ai pas trouvé **{what}** parmi les noms appris, et des sources n’ont pas répondu à temps : redemandez dans un instant."),
    "in_inventory_not_data": ("No dashboard, metric or index that I read names it: I have no figure of it.", "Aucun tableau de bord, métrique ou index que je lis ne le nomme : je n’ai aucun chiffre sur lui."),
    "wanted": ("Also wanted for this answer, not read: {what}.", "Cherché aussi pour cette réponse, pas lu : {what}."),
    "soon": ("*The rest is being read now: ask again in a minute.*", "*Le reste est en cours de lecture : redemandez dans une minute.*"),
    "attention": ("**{k} of {n} figures need attention**", "**{k} chiffres sur {n} demandent votre attention**"),
    "attention_1": ("**{k} of {n} figures needs attention**", "**{k} chiffre sur {n} demande votre attention**"),
    "was": ("**Nothing unusual now**", "**Rien d'inhabituel maintenant**"),
    "were": (": {k} of {n} figures were unusual and {are} back to usual", "\u00a0: {k} chiffre{s} sur {n} {ete} inhabituel{s}, revenu{s} \u00e0 la normale"),
    "others": ("; {k} more {were} unusual and {are} back to usual", " ; {k} autre{s} {ete} inhabituel{s}, revenu{s} \u00e0 la normale"),
    "back": ("back to usual", "revenu \u00e0 la normale"), "also": ("Also unusual: {what}.", "Aussi inhabituels : {what}."),
    "attention_one": ("**Unusual**", "**Inhabituel**"),
    "no_usual": ("**No alert**, but not enough history to say whether these values are usual",
                 "**Aucune alerte**, mais pas assez d'historique pour dire si ces valeurs sont habituelles"),
    "no_values": ("**No value could be read**", "**Aucune valeur n'a pu être lue**"),
    "together": ("Same time: {what}.", "Au même moment : {what}."),
    "normal": ("Normal: {what}.", "Normal : {what}."),
    "no_data": ("**No data in this period**", "**Aucune donnée sur cette période**"),
    "quiet": ("**No data**: {what}. The same period of the weeks before has none either.", "**Aucune donnée** : {what}. La même période des semaines d’avant n’en a pas non plus."),
    "empty": ("No data in this period: {what}.", "Aucune donnée sur cette période : {what}."),
    "unread": ("Not read: {what}.", "Non lu : {what}."),
    "usually": ("usually", "d'habitude"), "peak": ("peak", "pic"), "usual_peak": ("usual peak", "pic habituel"), "at": ("on", "le"), "now": ("now", "maintenant"), "end": ("at the end", "à la fin"), "better": ("Better than usual: {what}.", "Mieux que d’habitude : {what}."),
    "average": ("on average", "en moyenne"), "new": ("not there before", "absent auparavant"),
    "dated by": ("dated by {field}", "dat\u00e9 par {field}"), "source": ("Source", "Source"), "to": ("to", "au"),
    "llm_down": ("*The AI service did not answer ({why}): these are the figures, without its explanation.*",
                 "*Le service d'IA n'a pas répondu ({why}) : voici les chiffres, sans son explication.*"),
    "unsure": ("*Left out of the text: {what}, not found in the values read.*",
               "*Retiré du texte : {what}, absent des valeurs lues.*"),
    "pages": ("Team pages: {what}", "Pages de l'équipe : {what}"),
    "stale": ("no recent data", "pas de données récentes"),
    "only_reads": ("This service only reads. Daily reports are asked for, listed and stopped in supagent's own chat.",
                   "Ce service ne fait que lire. Les rapports quotidiens se demandent, se listent et s'arrêtent dans le chat de supagent."),
    "links_now": ("The links are read over the last 24 hours only. For figures of another period, name what you want: *failed jobs of {what} yesterday*.",
                  "Les liens sont lus sur les dernières 24 heures seulement. Pour les chiffres d'une autre période, dites lesquels : *échecs de {what} hier*."),
}


_A_NAME = re.compile(r"[^\s,;?!()]*(?:[\d_]|\w[.:/]\w)[^\s,;?!()]*|\b[A-Z]+(?:-[A-Z]+)+\b")


_ELIDED = re.compile(r"\b([Pp]as|[Pp]lus|[Nn]ombre|[Aa]utant|[Tt]otal|[Mm]oyenne) de (?=[aeiou\u00e9\u00e8\u00ea\u00e2\u00ee\u00f4][a-z\u00e0-\u00ff]{2})")


def elided(text: str) -> str:
    """(0.21.0) "pas d'incidents", never "pas de incidents": the name of a figure comes after a sentence that was written before it."""
    return _ELIDED.sub(lambda m: f"{m.group(1)} d\u2019", text)


def is_french(question: str, before: bool | None = None) -> bool:
    """The question's language, English when nothing says; a word or a name alone keeps the conversation's. (0.21.0) The pieces of a name are no words: srv-par-003 is not "par"."""
    question = _A_NAME.sub(" ", question or "")
    fr, en = len(FRENCH.findall(question)), len(ENGLISH.findall(question))
    if fr == en:
        return bool(before)
    return fr > en


def text(key: str, french: bool, **kw: Any) -> str:
    return TEXTS[key][1 if french else 0].format(**kw)


# --------------------------------------------------------------------------------------------- #
# for the LLM
# --------------------------------------------------------------------------------------------- #
def tokens(s: str) -> int:
    """About how many tokens a text is (names and figures: a little over 3 characters each)."""
    return int(len(s) / 3.2) + 1


def basis(readings: Iterable[Reading], french: bool | None = None) -> str:
    """What "usual" is in these figures: the 4 weeks before, or the days before for a source that keeps less. `french`: for
    a person, said only when it is not the weeks (None: for the LLM, always)."""
    done = [r for r in readings if r.compared]
    days = [r for r in done if r.against == "days"]
    if french is None:
        if not days:
            return "the same hours of the 4 weeks before"
        if len(days) == len(done):
            return "the same hours of the days before (its source keeps less than 3 weeks)"
        return "the same hours of the 4 weeks before, or of the days before for " + ", ".join(dict.fromkeys(r.title for r in days[:6]))
    if not days:
        return ""
    return "habituel = mêmes heures des jours d’avant (moins de 3 semaines d’historique)" if french else \
        "usual = same hours of the days before (less than 3 weeks of history)"


def _facts(x: Line, unit: str | None, level: bool) -> str:
    out = [("average " if level and x.last is not None else "") + human(x.value, unit)]
    if x.verdict == "new":
        out.append("none before")
    elif x.usual is not None:
        out.append(f"{'usual average' if level and x.peak is not None else 'usually'} {human(x.usual, unit)}" + (f" ({x.change:+.0f}%)" if x.change is not None and abs(x.change) >= 1 else ""))
    if level and x.verdict == "low":
        out.append(f"last {human(x.last, unit)}")
    elif level and x.peak is not None and (x.verdict in ODD or x.color):
        out.append(f"peak {human(x.peak, unit)}" + (f" at {x.peak_at}" if x.peak_at else "") +
                   (f" (usual peak {human(x.usual_peak, unit)})" if x.usual_peak is not None else ""))
        out.append(f"last {human(x.last, unit)}")
    if x.step:
        out.append(f"threshold crossed: {x.step}")
    if x.verdict in ("high", "low"):
        out.append(x.verdict.upper())
    elif x.verdict == "better":
        out.append("BETTER THAN USUAL")
    elif x.verdict == "spike":
        out.append("USUAL ON AVERAGE, UNUSUAL PEAK")
    return ", ".join(out)


def _odd(x: Line) -> bool:
    return x.verdict in ODD or bool(x.color)


STATES = {"alert": "ALERT", "unusual": "UNUSUAL", "stale": "NO RECENT DATA", "warning": "THRESHOLD CROSSED", "normal": "normal",
          "unknown": "NO VALUE"}


def _over(readings: Iterable[Reading]) -> str:
    return " This period is over: \"last\" and \"at its end\" are the values when it ended, not now." if any(r.over for r in readings) else ""


def for_llm(readings: list[Reading], w: Window, budget: int, focus: set[int] | None = None) -> str:
    """The figures in a few hundred tokens: the period, then a panel each, the unusual first; the panels the question
    names (`focus`) with their values, the others with one line. Cut at `budget` tokens, and said when it is."""
    focus = focus or set()
    lines = [f"PERIOD: {w.start:%a %d %b %Y %H:%M} to {w.end:%a %d %b %Y %H:%M} ({w.label}). \"usually\" is the median of "
             f"{basis(readings)}." + _over(readings)]
    used, left = tokens(lines[0]), 0
    worst: dict[tuple[str, str], int] = {}
    for r in readings:
        worst[(r.system, r.board_title)] = min(worst.get((r.system, r.board_title), 99), RANK[r.state])
    order = sorted(readings, key=lambda r: ((r.ident or id(r)) not in focus, worst[(r.system, r.board_title)], r.system,
                                            r.board_title, RANK[r.state]))
    board = None
    for r in order:
        head = []
        if (r.system, r.board_title) != board and r.system in NAMES:
            head.append(f"DASHBOARD {r.board_title} ({NAMES[r.system]})")
        elif (r.system, r.board_title) != board:
            head.append(f"SOURCE {r.board_title}")
        part = _panel(r, 12 if (r.ident or id(r)) in focus else 0)
        cost = tokens("\n".join(head + part))
        if used + cost > budget and used > budget // 3:
            part = part[:1]
            cost = tokens("\n".join(head + part))
            if used + cost > budget:
                left += 1
                continue
        board = (r.system, r.board_title)
        lines += head + part
        used += cost
    if left:
        lines.append(f"({left} more panels were read, all less important: not shown here)")
    same = together(readings)
    if same:
        lines.append("SAME TIME (peaks less than 45 minutes apart): " + "; ".join(same))
    return "\n".join(lines)


def _panel(r: Reading, wide: int) -> list[str]:
    name = f"- {r.title or 'panel'}"
    if r.status == "empty":
        return [f"{name}: read, no data in this period: nothing to say about it"]
    if r.status not in ("ok", "quiet"):
        return [f"{name}: {STATES[r.state]}: {r.reason or r.status}"]
    if r.status == "quiet":
        return [f"{name}: {r.reason}"]
    extra = "".join([f" [{r.note}]" if r.note else "", f" [data until {r.until}]" if r.until else "", f" [dates without hours: these are over {r.days}{', today not over: not compared' if r.open else ''}]" if r.days else "", f" [NO RECORD IN THE PERIOD: these are over {r.own}, not compared]" if r.own else "",
                     f" [{r.reason}]" if r.reason else "",
                     "" if any(x.verdict for x in r.lines) else " [no history to compare]"])
    odd = [x for x in r.lines if _odd(x)]
    calm = [x for x in r.lines if not _odd(x)]
    out = [f"{name}: {STATES[r.state]}{extra}"]
    for x in odd[:max(6, wide)]:
        out.append(f"    {x.name or r.title}: {_facts(x, r.unit, r.level)}")
    if len(odd) > max(6, wide):
        out.append(f"    {len(odd) - max(6, wide)} more unusual")
    if wide and calm:
        room = max(3, wide - len(odd))
        out += [f"    {x.name or r.title}: {_facts(x, r.unit, r.level)}" for x in calm[:room]]
        rest = len(calm) - room + r.more
        if rest > 0:
            out.append(f"    {rest} more, lower and normal")
    elif calm:
        out[0 if not odd else -1] += (" | " if odd else ": ") + ("normal: " if odd else "") + "; ".join(
            f"{x.name or r.title} {human(x.value, r.unit)}" for x in calm[:3]) + (
            f"; {len(calm) - 3 + r.more} more" if len(calm) + r.more > 3 else "")
    return out


# --------------------------------------------------------------------------------------------- #
# what happened at the same time
# --------------------------------------------------------------------------------------------- #
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _minutes(at: str) -> int | None:
    m = re.fullmatch(r"(\w{3}) (\d\d):(\d\d)", at or "")
    return DAYS.index(m.group(1)) * 1440 + int(m.group(2)) * 60 + int(m.group(3)) if m and m.group(1) in DAYS else None


def groups(readings: Iterable[Reading], within: int = 45) -> list[list[tuple[int, Reading, Line]]]:
    """The unusual lines of different panels whose peaks are close in time, group by group: often one incident."""
    peaks = [(at, r, x) for r in readings for x in r.lines[:8]
             if (at := _minutes(x.peak_at)) is not None and x.verdict in ("high", "spike")]
    peaks.sort(key=lambda p: p[0])
    out, i = [], 0
    while i < len(peaks):
        group = [p for p in peaks[i:] if p[0] - peaks[i][0] <= within]
        if len({p[1].title for p in group}) > 1:
            out.append(group)
        i += max(1, len(group))
    return sorted(out, key=lambda g: -len(g))[:3]


def _clock(minutes: int) -> str:
    return f"{DAYS[minutes // 1440]} {minutes % 1440 // 60:02d}:{minutes % 60:02d}"


def _named(r: Reading, x: Line) -> str:
    return f"{r.title} ({x.name})" if x.name and x.name != r.title else r.title


def together(readings: Iterable[Reading], within: int = 45) -> list[str]:
    """Each group in one line, its first time first."""
    return [f"{_clock(g[0][0])}: " + ", ".join(dict.fromkeys(_named(r, x) for _t, r, x in g[:6])) for g in groups(readings, within)]


def for_summary(readings: list[Reading], w: Window, budget: int) -> str:
    """What a summary or a "why" needs, grouped by the code: the peaks of one moment together, in the order of time; the
    other unusual figures, each said to be of another time or without one; the names of the normal panels."""
    out = [f"PERIOD: {w.start:%a %d %b %H:%M} to {w.end:%a %d %b %H:%M} ({w.label}). usual = {basis(readings)}.{_over(readings)}"]
    done: set[int] = set()

    def fact(r: Reading, x: Line, timed: bool) -> str:
        done.add(id(x))
        if x.peak is not None and x.peak_at and r.level:
            low = x.verdict == "low"
            said = f"average {human(x.value, r.unit)}" if low else f"peak {human(x.peak, r.unit)}"
            return f"- {_named(r, x)}: {said}" + ("" if low else f" at {x.peak_at}") + (
                f", usual peak {human(x.usual_peak, r.unit)}" if x.usual_peak is not None and not low else "" if x.usual is None else
                f", usual {human(x.usual, r.unit)}" if low else
                f" (its average {human(x.value, r.unit)}, usual average {human(x.usual, r.unit)})") + f", {'at its end' if r.over else 'now'} {human(x.last, r.unit)}"
        return f"- {_named(r, x)}: {human(x.value, r.unit)}" + (
            ", never before" if x.verdict == "new" else f", usual {human(x.usual, r.unit)}" if x.usual is not None else "") + (
            f" ({x.step})" if x.step else "") + ("; its time is not known" if timed else "")

    moments = groups(readings)
    for g in moments:
        first, last = g[0][0], g[-1][0]
        out.append(f"SAME TIME, {_clock(first)}" + (f" to {last % 1440 // 60:02d}:{last % 60:02d}" if last != first else "") + ":")
        out += [fact(r, x, True) for _t, r, x in g[:8]]
    rest = [(r, x) for r in sorted(readings, key=lambda r: RANK[r.state]) for x in r.lines[:6] if _odd(x) and id(x) not in done]
    if rest or any(r.state == "stale" for r in readings):
        out.append("OTHER UNUSUAL FIGURES (not at that time, no link known):" if done else "UNUSUAL FIGURES:")
        for r, x in rest:
            line = fact(r, x, bool(moments))
            if tokens("\n".join(out) + line) > budget:
                out.append("- others, less important")
                break
            out.append(line)
        out += [f"- {r.title}: no recent data ({r.reason})" for r in readings if r.state == "stale"]
    calm = [r.title for r in readings if r.state == "normal" and not r.partial]
    if calm:
        out.append("NORMAL: " + ", ".join(calm[:20]))
    unsure = [r.title for r in readings if _unsure(r)]
    if unsure:
        out.append("NOT COMPARED IN TIME (do not call them normal): " + ", ".join(unsure[:8]))
    lost = [r.title for r in readings if r.state == "unknown" and r.status != "empty"]
    if lost:
        out.append("NOT READ: " + ", ".join(lost[:8]))
    return "\n".join(out)


# --------------------------------------------------------------------------------------------- #
# for a person
# --------------------------------------------------------------------------------------------- #
def period(w: Window, french: bool, readings: Iterable[Reading] = ()) -> str:
    same = w.start.date() == w.end.date()
    if w.label.startswith(f"{w.start:%d/%m %H:%M}"):          # (its label is its dates already)
        return w.label
    out = f"{w.label} ({w.start:%d/%m %H:%M} {'à' if same and french else text('to', french)} {w.end:%H:%M})" if same else \
        f"{w.label} ({w.start:%d/%m %H:%M} {text('to', french)} {w.end:%d/%m %H:%M})"
    return out


def _beside(line: str) -> str:
    """A line of point() without its name, which may hold a ": " of its own."""
    return re.sub(r"^\*\*.*?\*\*\s?:\s*", "", line)


def by(r: Reading, x: Line, french: bool) -> str:
    """How far it is from its usual: "+34%", in points for a part ("+7.8 pts")."""
    out = how_far(x.value, x.usual, r.unit) or (f"{x.change:+.0f}%" if x.change else "")
    return out.replace(".", ",") if french else out


def point(r: Reading, x: Line, french: bool, alone: bool = False, whole: bool = False) -> str:
    """One unusual line: **panel, series**: what it is now and its usual, or its peak when that is over. `alone`: its panel is named already;
    `whole`: its figure over the period first (the question asked for it)."""
    name = r.title if not x.name or norm(x.name) in norm(r.title) else x.name if alone else f"{r.title}, {x.name}"
    gone, high = None if whole else back(r, x), x.verdict != "low" and x.peak is not None and x.peak_at and x.peak != x.value
    if gone is not None and (high or not gone):               # (0.19.0) somebody on call asks "is it still so?" first
        top = f"{text('peak', french)} {fig(x.peak, r.unit, french)} {text('at', french)} {_day(x.peak_at, french)}" if high else ""
        now = f"{text('now', french)} {fig(x.last, r.unit, french)}"
        return f"**{name}**: " + (f"{top}, {now}, {text('back', french)}" if gone else f"{now} ({text('usually', french)} {fig(x.usual, r.unit, french)})" + (f"; {top}" if top else ""))
    out = fig(x.value, r.unit, french) + (f" {text(f'moment_{r.most}' if r.most else 'average', french)}" if r.level and x.last is not None else "")
    if x.verdict == "new":
        out += f", {text('new', french)}"
    elif x.usual is not None:
        out += f", {text('usually', french)} {fig(x.usual, r.unit, french)}" + (
            f" ({by(r, x, french)})" if x.change is not None and abs(x.change) >= 1 and by(r, x, french) else "")
    if r.level and x.verdict == "low":                     # too low: its highest value says nothing
        out += f"; {text('end' if r.over else 'now', french)} {fig(x.last, r.unit, french)}" if x.last is not None else ""
    elif r.level and x.peak is not None and x.peak_at and x.peak != x.value:
        out += f"; {text('peak', french)} {fig(x.peak, r.unit, french)} {text('at', french)} {_day(x.peak_at, french)}"
        if x.usual_peak is not None:
            out += f" ({text('usual_peak', french)} {fig(x.usual_peak, r.unit, french)})"
        out += f", {text('end' if r.over else 'now', french)} {fig(x.last, r.unit, french)}"
    return f"**{name}**: {out}"


def checked(r: Reading, w: Window) -> dict[str, Any]:
    """A metric set for a thing, on its card: its state, its figure and its usual one (0.16.0)."""
    if r.state == "unknown" or not r.lines:
        return {"text": "no data in this period" if r.status == "empty" else r.reason if (r.zero or r.blank) and r.reason else f"not read: {r.reason or r.status}", "state": "", "period": w.label}
    x = min(r.lines, key=lambda x: (not _odd(x), -abs(x.change or 0)))
    said = _beside(point(r, x, False))
    wide = f" (for all: {r.note})" if r.note else ""
    return {"text": (f"{x.name}: " if len(r.lines) > 1 and x.name else "") + said + (f" and {len(r.lines) - 1} more, normal" if len(r.lines) > 1 else "") + wide, "period": r.days or w.label,
            "state": "" if r.note else "alert" if x.color == "bad" else "unusual" if _odd(x) else "normal"}


def _day(at: str, french: bool) -> str:
    if not french:
        return at
    d = dict(zip(DAYS, ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")))
    return f"{d.get(at[:3], at[:3])} {at[4:]}"


def _unsure(r: Reading) -> bool:
    """Nothing unusual was seen, but its usual values were not all read in time: not known to be normal."""
    return r.partial and r.state == "normal"


def not_read(readings: list[Reading]) -> int:
    """How many panels gave no answer (an empty one was read): "nothing unusual" is never said of them."""
    return sum(1 for r in readings if r.state == "unknown" and r.status != "empty")


def headline(readings: list[Reading], w: Window | None, french: bool, about: str = "") -> str:
    """The state in one line, told by the code and never by the LLM: how many figures need attention, over what period.
    `about`: the value the panels were filtered on. `w`: None when the period is said already (the daily report)."""
    when, going = f", {w.label}" if w is not None else "", []
    read, end = [r for r in readings if r.state != "unknown"], ""
    odd = [r for r in read if r.state != "normal"]
    if not read:
        said = text("no_data" if readings and all(r.status == "empty" for r in readings) else "no_values", french)
    elif odd:
        going, over = going_on(read)
        said = text("attention_one", french) if len(read) == 1 else text("was", french) if not going else \
            text("attention" if len(going) > 1 else "attention_1", french, k=len(going), n=len(read))
        end = "" if len(read) == 1 or not over else _were("others" if going else "were", len(over), len(read), french)
    elif not any(x.verdict for r in read for x in r.lines):
        said = text("no_usual", french)
    else:
        said = text("one_normal", french) if len(read) == 1 else text("all_normal", french, n=len(read))
    lost = not_read(readings)
    if not odd and read and lost >= len(read):               # "all normal" is not said of what most panels did not say
        said = text("some_normal", french, n=len(read), lost=lost)
        return said + (f" {'pour' if french else 'for'} {about}" if about else "") + when + "."
    unsure = sum(1 for r in read if _unsure(r))              # (a sure count is given only when all of them were compared)
    if unsure and going:
        said = said.replace("**", "**Au moins " if french else "**At least ", 1)
    elif unsure and any(x.verdict for r in read for x in r.lines):
        said = text("so_far", french)
    s = "s" if french else ""
    less = [f"{lost} {f'non lu{s if lost > 1 else str()}' if french else 'not read'}"] if lost and read else []
    less += [f"{unsure} {f'non comparé{s if unsure > 1 else str()} à temps' if french else 'not compared in time'}"] if unsure else []
    return said + (f" {'pour' if french else 'for'} {about}" if about else "") + (f" ({', '.join(less)})" if less else "") + when + end + "."


def _gone(r: Reading) -> bool | None:
    """All that was unusual there is back to usual (True), something is not (False), it cannot be said (None)."""
    some = [back(r, x) for x in r.lines if _odd(x)]
    return False if False in some else True if some and all(some) else None


def going_on(read: list[Reading]) -> tuple[list[Reading], list[Reading]]:
    """(0.19.0) (what is unusual and goes on, or cannot be said to be over; what was unusual and is back to usual). The one place that says how many
    figures need attention: the answer, the daily report and the card of the empty chat count the same."""
    odd = [r for r in read if r.state not in ("normal", "unknown")]
    return [r for r in odd if _gone(r) is not True], [r for r in odd if _gone(r) is True]


def worst_first(odd: Iterable[Reading]) -> list[Reading]:
    """What goes on first, then the worst."""
    return sorted(odd, key=lambda r: ((False, None, True).index(_gone(r)), RANK[r.state]))


def _were(key: str, k: int, n: int, french: bool) -> str:
    many = k > 1
    return text(key, french, k=k, n=n, s="s" if many else "", were="were" if many else "was", are="are" if many else "is", ete="ont \u00e9t\u00e9" if many else "a \u00e9t\u00e9")


def down_now(readings: list[Reading], who: str, french: bool) -> str:
    """(0.19.0) "How is srv-1?": that it does not answer comes before all its figures."""
    from supagent.light.resources import DOWN

    some = [(r.called or r.title).partition(" (")[0] for r in readings if any(x.step == DOWN for x in r.lines)]
    return text("@down_first", french, who=who, what=first_of(some, 4, french)) + "\n\n" if some else ""


def brief(readings: list[Reading], w: Window, french: bool, most: int = 5, focus: set[int] | None = None,
          said: str | None = None, about: str = "") -> str:
    """The whole answer without the LLM: what is unusual, with its figures; what is normal; what was not read. `focus`:
    the panels the question names, their values given though normal. `said`: the LLM's few sentences, put between the state
    and the figures (they say what happened at the same time)."""
    read = [r for r in readings if r.state != "unknown"]
    odd = worst_first(r for r in read if r.state != "normal")
    calm = [r for r in read if r.state == "normal" and not r.partial]
    lost = [r for r in readings if r.state == "unknown"]
    out = [headline(readings, w, french, about)]
    if said is not None:
        out += ["", said]
    points: list[str] = []
    after: list[str] = []
    asked = [r for r in read if (r.ident in (focus or ()) or about and r.system in ("metric", "field")) and r.lines]      # (a metric set for this thing is about it)
    if odd and len(asked) <= 3:                            # what the question names comes first, normal or not
        odd.sort(key=lambda r: r not in asked)
        points = [point(r, x, french) for r in asked if r.state == "normal" for x in r.lines[:2]]
        calm = [r for r in calm if r not in asked]
        most += len(points)
        if any(r in asked for r in odd):                   # one of them is unusual: that one first
            points, after = after, points
    for turn in range(3):                                  # each panel's first line, then the second ones
        for r in odd:
            if r.state == "stale":
                if turn == 0:
                    points.append(f"**{r.title}**: {text('stale', french)} ({r.reason})")
                continue
            lines = sorted((x for x in r.lines if _odd(x)), key=lambda x: not _cited(x, said))
            if turn < len(lines):
                points.append(point(r, lines[turn], french, whole=r in asked))
    points += after
    if not odd:                                            # a question on one thing: its value, though normal
        named = [r for r in read if r.ident in (focus or ())] or (read if len(read) <= 2 else [])
        if named and len(named) == 1:
            out[0] += f" **{named[0].title}**:"
        for r in named[:3]:
            points += [point(r, x, french, len(named) == 1) for x in r.lines[:most if len(named) == 1 else 2]]
    out += [""] + [f"- {p}" for p in points[:most]] if points else []
    if (more := [r.title for r in odd if not any(p.startswith(f"**{r.title}") for p in points[:most])]):
        out += ["", text("also", french, what=first_of(more, 8, french))]
    same = together(readings)
    if same and said is None:
        out += ["", text("together", french, what="; ".join(same))]
    good = [(r, x) for r in calm for x in r.lines[:3] if x.verdict == "better"]
    if good and (odd or len(read) > 2):
        out += ["", text("better", french, what="; ".join(f"{_named(r, x)} {fig(x.value, r.unit, french)} ({text('usually', french)} {fig(x.usual, r.unit, french)})" for r, x in good[:4]))]
        calm = [r for r in calm if r not in [g for g, _x in good[:4]]]
    if calm and odd:
        out += ["", text("normal", french, what=first_of([r.title for r in calm], 8, french))]
    if lost:
        out += ["", unread(lost, french)]
    slow = [r for r in read if r.partial]
    if slow:
        out += ["", text("uncompared", french, what=first_of([r.title for r in slow], 5, french))]
    if slow or any(r.status == "late" and "ask for it alone" not in str(r.reason) for r in lost):
        out += ["", text("soon", french)]
    return "\n".join(out)


ROWS_SHOWN = 12


# a yes or no question about the usual ("is it normal?", "is it slower than usual?", "anything unusual?"); never one that asks for a figure ("how many more than usual?")
_ASKS_YES = re.compile(r"^\W*(?:(?:so|and|but|ok|hi|hello|et|mais|alors|donc|bonjour)\W+)*(?:is|are|was|were|do|does|did|has|have|isn'?t|aren'?t|est|sont|etait|etaient|est[- ]ce|c'est|y a[- ]t[- ]il|y a|a[- ]t[- ]on|avons)\b|"
                       r"^\W*(?!.*\b(?:how|what|why|which|who|when|where|combien|pourquoi|quels?|quelles?|qui|comment|quand)\b).*\?\W*$")
_THAN_USUAL = re.compile(r"\b(more|higher|greater|bigger|larger|longer|slower|faster|quicker|later|earlier|sooner|less|fewer|lower|smaller|shorter|worse|better|plus|moins)\b[^?]*?\b(?:than|que|qu')\s*(?:it |they )?(?:the |is |are |as |d'|de |l'|a l')?\s*"
                         r"(?:usual\w*|normal\w*|habitude|ordinaire|average|before)\b")
# (0.19.1) "is SHOP getting slower?", "de plus en plus lent ?": than usual
_GETTING = re.compile(r"\b(?:getting|gotten|got|become|becoming|becomes|gone|going)\s+(?:much |a lot |even |really |any )?(more|higher|greater|bigger|larger|longer|slower|faster|quicker|later|less|fewer|lower|smaller|shorter|worse|better)\b(?!.*\bthan\b)")
_MORE_AND_MORE = re.compile(r"\bde (plus|moins) en (?:plus|moins)\b\s*([a-z]*)")


_LESS = ("earlier", "sooner", "less", "fewer", "lower", "smaller", "shorter", "moins")
_NOT_USUAL = re.compile(r"\b(?:un|ab|a)(?:usual\w*|normal\w*)\b|\binhabituel\w*\b|\bstrange\b|\bodd\b|\bbizarre\w*\b|\betrange\w*\b|"
                        r"\b(?:problems?|issues?|trouble)\s+(?:with|on|in|for|about)\b|\bproblemes?\s+(?:avec|sur|dans|de|du|des)\b|\bworr(?:y|ied|ying)\b|\bconcerned\b|\bserious\b|\bgrave\b|\bneed to act\b|\binquiet\w*\b|\b(?:a|un)\s+(?:problem|issue|probleme)\W*$")
_IS_USUAL = re.compile(r"\b(?:normal\w*|usual|habituel\w*|ok|okay|fine|good|healthy|alright|all right|bien|bons?|bonnes?)\W*(?:$|today|yesterday|now|this|these|last|in|on|for|hier|aujourd|cette|ce|sur|pour)|\b(?:normal\w*|usual|habituel\w*)\b")
_TIMED = re.compile(r"^(?:n|u|\u00b5|m)?s\b|^min\b|^h\b|second|minute|hour|durat|latenc|time|elapsed|temps|delay", re.I)


OWN_FAULT = (AttributeError, TypeError, LookupError, NameError, ArithmeticError, AssertionError, NotImplementedError, UnicodeError)


def crashed(ex: BaseException, french: bool, answer: int = 0) -> str:
    """(0.19.0) An error that nothing caught, as a person reads it: whose fault it is, what to do now, and where the administrator finds the rest."""
    at = traceback.extract_tb(ex.__traceback__)
    where = next((f"{f.filename.rpartition('supagent/')[2]}:{f.lineno}" for f in reversed(at) if "supagent" in f.filename.rpartition("site-packages")[2]), "")
    what = f"{f'answer {answer}, ' if answer else ''}{type(ex).__name__}{f' in {where}' if where else ''}"
    return text("crashed", french, what=what) if isinstance(ex, OWN_FAULT) else text("failed", french, why=_short(ex).rstrip("."), what=what)


def place_of(name: str, readings: list[Reading], french: bool) -> str:
    """(0.19.1) "Was that on POOL_B?" after a list: yes when it is the first, else no, its value, its place, and who is."""
    r = next((r for r in readings if len(r.every) > 1), None)
    if r is None:
        return ""
    ranked = sorted(((v, k) for k, v in r.every.items() if v is not None and k not in NAMELESS), key=lambda x: (x[0] if r.lowest else -x[0], x[1]))
    at = next((n for n, (_v, k) in enumerate(ranked, 1) if norm(k) == norm(name)), 0)
    top, first = ranked[0]
    if not at:
        return text("place none", french, name=name, n=len(ranked))
    shown = fig(ranked[at - 1][0], r.unit, french)
    if ranked[at - 1][0] == top:
        return text("place first", french, name=ranked[at - 1][1], v=shown)
    return text("place", french, name=ranked[at - 1][1], v=shown, at=at, n=len(ranked), first=first, top=fig(top, r.unit, french))


# (0.19.1) "is the pricing slow?", "is the queue long today?": more than usual? A limit of its own ("too high", "slow for the web") is no usual
_MUCH = {"slow": "slower", "slowly": "slower", "high": "higher", "low": "lower", "long": "longer", "large": "larger", "big": "bigger", "fast": "faster", "quick": "quicker", "short": "shorter",
         "lent": "plus lent", "lente": "plus lent", "lents": "plus lent", "lentes": "plus lent", "eleve": "plus haut", "elevee": "plus haut", "eleves": "plus haut", "elevees": "plus haut", "haut": "plus haut", "haute": "plus haut",
         "longue": "plus long", "longues": "plus long", "bas": "moins", "basse": "moins", "faible": "moins", "faibles": "moins", "rapide": "plus rapide", "rapides": "plus rapide"}
_SO_MUCH = re.compile(r"^(?P<a>\W*(?:(?:so|and|but|ok|et|mais|alors|donc)\W+)*(?:is|are|was|were|est[- ]ce que|est|sont|etait|etaient|[a-z' -]+? (?:est|sont|etait|etaient))\b[^?]*?)\b(?:very |really |quite |tres |vraiment |plutot )?(?P<w>" + "|".join(_MUCH)
                      + r")(?P<z>(?: (?:now|today|tonight|yesterday|this \w+|last \w+|at the moment|right now|lately|en ce moment|aujourd'hui|hier|hier soir|ce \w+|cette \w+))?\W*)$")


_USUAL = ("than usual", "que d'habitude")


def _so_much(plain: str, timed: bool) -> str:
    m = _SO_MUCH.match(plain)
    if m is None or not timed and re.match(r"slow|fast|quick|lent|rapid|vite", m["w"]) or re.search(r"\b(?:how|which|who|what|why|when|too|as|quels?|quelles?|qui|trop|aussi|combien|pourquoi)\b", plain):
        return plain
    word = _MUCH[m["w"]]
    return f"{m['a']}{word} {_USUAL[word.startswith(('plus', 'moins'))]}{m['z']}"


_MONEY = re.compile(r"\b(?:(?P<lost>los(?:e|es|t|ing)|perd\w*|in the red|dans le rouge|negati\w*)|ma[dk]e|making|earn\w*|win|won|gagn\w*|positi\w*|in the black|profitable|rentable)\b(?: (?:any|some|of|de))*(?: (?:money|cash|profits?|l'argent|argent)\b|(?<=red)|(?<=rouge)|(?<=black)|(?<=ive)|(?<=if)|(?<=able))")
_CURRENCY = re.compile(r"[A-Z]{3}|[$\u20ac\u00a3]|(?:euro|dollar|pound)s?")


def is_normal(q: str, readings: list[Reading], french: bool, beside: bool = False) -> str:
    """(0.19.0) Yes or no first, when the question asks it of the usual and the usual of what is read is known. `beside`: on the line of the figure."""
    plain, lines = norm(q).replace("\u2019", "'"), [x for r in readings for x in r.lines]
    compared = [x for x in lines if x.usual is not None]
    if (m := _MONEY.search(plain)) and _ASKS_YES.search(plain) and not re.search(r"\b(?:than|que|more|less|plus|moins)\b", plain) and len(lines) == 1 and lines[0].value and _CURRENCY.fullmatch(readings[0].unit or ""):      # (0.19.1) "did we make money yesterday?"
        return text("yes" if (lines[0].value > 0) == (m["lost"] is None) else "no", french) + (" " if beside else "\n\n")
    if not compared or 2 * len(compared) < len(lines) or not _ASKS_YES.search(plain):      # (some names of a ranking are new)
        return ""
    lines = compared
    timed = any(_TIMED.search(r.unit or "") or _TIMED.search(f"{r.title} {r.called}") for r in readings)
    plain = _so_much(plain, timed)
    plain = _MORE_AND_MORE.sub(r"\1 \2 que d'habitude", _GETTING.sub(r"\1 than usual", plain))
    key = ""
    if than := _THAN_USUAL.search(plain):
        word = than.group(1)
        if word in ("slower", "faster", "quicker", "worse", "better") or word in ("plus", "moins") and re.search(r"\b(?:lent|rapide|vite)", than.group(0)):
            quick = word in ("faster", "quicker") or re.search(r"\b(?:rapide|vite)", than.group(0)) is not None
            less = (quick if timed else not quick) != (word == "moins") if word not in ("worse", "better") else None
        else:
            less = word in _LESS
        way = {(x.value or 0) < (x.usual or 0) for x in lines if _odd(x)}
        key = "as_usual" if not way else "yes_odd" if less is None else "yes_less" if less in way and less else "yes_more" if less in way else "no_less" if True in way else "no_more"
    elif _NOT_USUAL.search(plain):
        key = "yes_odd" if any(_odd(x) for x in lines) else "as_usual"
    elif _IS_USUAL.search(plain):
        key = "not_normal" if any(_odd(x) for x in lines) else "is_normal"
        if key == "is_normal" and (more := _more_that_failed(readings)):
            name, x = more
            return text("more_bad", french, name=name, v=fig(x.value, None, french), u=fig(x.usual, None, french)) + (" " if beside and len(lines) == 1 else "\n\n")
    return text(key, french) + (" " if beside and len(lines) == 1 else "\n\n") if key else ""


def _more_that_failed(readings: list[Reading]) -> tuple[str, Line] | None:
    """(0.19.1) 3 failures instead of 0.5: too few to be called unusual, but "is the batch ok?" is not "yes, this is normal"."""
    from supagent.light import kpis

    return next(((r.called or r.title, x) for r in readings if r.adds and kpis.went_wrong(f"{r.called} {r.title}") for x in r.lines
                 if x.usual is not None and x.value is not None and x.value - x.usual >= 2 and x.value >= 2 * x.usual), None)


def odd_first(answer: str, french: bool) -> str:
    """(0.19.1) "Is the grid ok?": "No, this is not normal.", and what is not normal on the same line: it stood under a table of fifteen pools whose first one was normal."""
    head, _cut, rest = answer.partition("\n\n")
    if head.strip() not in (text("not_normal", french).strip(), text("yes_odd", french).strip()):
        return answer
    parts = rest.split("\n\n")
    begins = TEXTS["asked_unusual"][int(french)].partition("{")[0]
    odd = next((x for x in parts if x.startswith(begins)), "")
    return "\n\n".join([f"{head.strip()} {odd}", *(x for x in parts if x is not odd)]) if odd else answer


_THAN = re.compile(r"^\W*(?:(?:and|et|so|ok)\W+)*(?:is|are|was|were|did|does|do|has|have|est[- ]ce qu\w*)\b\s*(?P<a>.+?)\b(?:any |much |a bit |\w+ )?(?P<how>worse|slower|higher|more|bigger|larger|longer|busier|better|faster|less|lower|fewer|smaller|shorter|"
                   r"quicker|plus|moins|pire|mieux|meilleure?)\b[^?]*?\b(?:than|que|qu')\s*(?P<b>.+?)\W*$")
_FEWER = re.compile(r"faster|less|lower|fewer|smaller|shorter|quicker|moins")
_GOOD, _BAD = re.compile(r"better|mieux|meilleure?"), re.compile(r"worse|pire")
_YES_NO = re.compile(r"^\*\*(?:Yes|No|Oui|Non)(?:\.\*\*|\*\* ?:)\s+")
_LEADS = re.compile(r"^\*\*(?P<name>[^*]+)\*\* (?:has the (?P<en>most|highest|longest|biggest|largest|slowest|worst|fewest|lowest|shortest|smallest|fastest|best)|(?P<fr>est en t\u00eate|a le plus|a le moins|est le plus bas))\b")


def than_first(answer: str, q: str, french: bool) -> str:
    """(0.19.1) "Is SHOP worse than STOCK?": "Yes.", before who comes first. Nothing when neither of the two leads, or when the words do not say which way."""
    m, first = _THAN.search(norm(q.replace("\u2019", "'"))), next((x for x in (_LEADS.search(p) for p in answer.split("\n\n")[:3]) if x is not None), None)
    if m is None or first is None or answer.startswith((text("yes", french), text("no", french))) or re.search(r"\bplus (?:rapide|court|petit|faible|bas)|\b(?:better|worse|slower|faster|higher|lower|more|less|plus|moins|pire|mieux) (?:or|ou)\b", norm(q)):
        return answer
    from supagent.light.proof import written

    name, said = norm(first["name"]), norm(answer)
    who = "a" if written(name, m["a"]) else "b" if written(name, m["b"]) else ""
    other = [w for w in re.findall(r"[\w.-]+", m["b" if who == "a" else "a"]) if re.search(r"[a-z]", w) and len(w) > 1]
    if not who or not other or not any(written(w, said) and w not in ("the", "yesterday", "today", "last", "usual") for w in other):      # ("higher than 80 %", "than yesterday")
        return answer
    lowest = (first["en"] or "") in ("fewest", "lowest", "shortest", "smallest", "fastest", "best") or first["fr"] in ("a le moins", "est le plus bas")
    fewer = bool(_FEWER.fullmatch(m["how"]))
    if _GOOD.fullmatch(m["how"]) or _BAD.fullmatch(m["how"]):      # ("better" is a higher profit, and fewer failures; of a number that is neither, nothing is said)
        low, high = (better(first.string.split("|")[0], x) for x in ("low", "high"))
        if low == high:
            return answer
        fewer = low == bool(_GOOD.fullmatch(m["how"]))
    yes = (who == "a") ^ fewer ^ lowest
    return text("yes" if yes else "no", french) + " " + answer


def not_all_read(answer: str, french: bool) -> str:
    """(0.22.0) The answer without "Normal": what would say it could not be read. What was read stays, as what it is."""
    for key in ("one_normal", "all_normal"):
        said = re.escape(text(key, french, n="@")).replace("@", r"\d+")
        answer = re.sub(said, lambda _m: text("rest_normal", french), answer, count=1)
    return answer


def no_word(answer: str) -> str:
    """The answer without its first "Yes." or "No.": what was asked was not applied to it, or something near it was read."""
    rest = _YES_NO.sub("", answer)
    return rest[:1].upper() + rest[1:] if rest != answer else answer


_ALL_WELL = re.compile(r"^\W*(?:(?:did|have|has|are|is|were|was|do)\b[^?]*\b(?:all|every|each|everything)\b|(?:est[- ]ce que )?(?:tous|toutes) (?:l|n|m|c)es\b|(?:\w+ ){0,3}(?:sont|ont)\b[^?]*\b(?:tous|toutes)\b)")
_WELL = re.compile(r"\b(?:ok|okay|fine|good|well|(?:on|in) time|succe\w+|finish\w*|complet\w*|done|deliver\w*|sent|arriv\w*|go(?:ne)? out|went|run|ran|work\w*|pass\w*|a l'heure|bien|reussi\w*|termin\w*|livre\w*|envoye\w*|parti\w*)\b")


_ON_AVERAGE = re.compile(r"\b(?:average|avg|mean|moyenn?e?s?)\b")
_EACH_ONE = re.compile(r"\b(?:by|per|each|every|which|top|par|chaque|quel(?:le)?s?|most|highest|lowest|plus|moins)\b")


def average_of(q: str, readings: list[Reading], french: bool, asked_: bool = False) -> str:
    """(0.19.0) "What is the average CPU of the servers?": the one number first, over all the names that were read; who is above comes after."""
    plain = norm(q)
    if len(readings) != 1 or not asked_ and (not _ON_AVERAGE.search(plain) or _EACH_ONE.search(plain)):
        return ""
    r, some = readings[0], [v for k, v in readings[0].every.items() if k not in NAMELESS]
    if not r.level or not r.full or len(some) < 3:
        return ""
    return text("average_of", french, v=fig(sum(some) / len(some), r.unit, french), n=f"{len(some):,}", what=(r.called or r.title).partition(" (")[0]) + "\n\n"


def all_well(q: str, readings: list[Reading], measures: list[Any], french: bool) -> str:
    """(0.19.0) "Did all the reports go out on time?": no, and how many did not; yes, when what counts the late and the failed ones finds none."""
    from supagent.light.kpis import bad

    plain = norm(q).replace("\u2019", "'")
    if len(readings) != len(measures) or not _ALL_WELL.search(plain) or not _WELL.search(plain):
        return ""
    wrong = [(r, sum(r.every.values())) for r, m in zip(readings, measures) if isinstance(m[2], dict) and m[2].get("agg") == "count" and (r.every or r.zero) and any(
        c[1] == "=" and len(bad([str(v) for v in c[2]])) and all(bad([str(v)]) for v in c[2]) for c in m[2].get("only") or [])]
    if not wrong:
        return ""
    some = [(r, n) for r, n in wrong if n > 0] or wrong
    no = any(n > 0 for _r, n in some)
    word = ("Non" if no else "Oui") if french else ("No" if no else "Yes")
    return f"**{word}**{' ' if french else ''}: " + ", ".join(f"{fig(n, None, french)} {(r.called or r.title)[:1].lower() + (r.called or r.title)[1:]}" for r, n in some) + ".\n\n"


_ANY_THERE = re.compile(r"^\W*(?:(?:and|et|so|ok|but)\W+)*(?:(?:is|are|was|were) there\b|(?:did|do|does|have|has|had) (?:we|you|i|any|some(?:one|body|thing)?)\b|(?:is|are|was|were|has|have|did) any\b|any\b|(?:est[- ]ce qu'?(?:e|il y a)?\s*)?"
                        r"(?:il )?y a(?:[- ]t[- ]il)?\b|a[- ]t[- ]on\b|avons[- ]nous\b|avez[- ]vous\b)")
_IS_SO = re.compile(r"^\W*(?:(?:and|et|so|ok|but)\W+)*(?:is|are|was|were|est[- ]ce que|l[ea]s?)\b(?! there\b)[^?]*?(?P<state>[a-z]+)\W*$")
_HOW_MANY = re.compile(r"\b(?:how (?:many|much|long|often)|which|what|who|when|where|why|than|more|less|fewer|too many|enough|combien|quel(?:le)?s?|qui|quand|pourquoi|plus|moins|trop|assez|normal|usual|all|every|each|tous|toutes|or|ou)\b")


def any_there(q: str, readings: list[Reading], measures: list[Any], french: bool) -> str:
    """(0.19.1) "Are there late shipments?", "did any job fail?", "are the reports late today?": yes or no, before how many. Of a state that the question says, and of nothing else."""
    from supagent.light.agent import TIME_WORD
    from supagent.light.kpis import went_wrong

    plain = norm(q).replace("\u2019", "'")
    if len(readings) != 1 or len(measures) != 1 or _HOW_MANY.search(plain) or not isinstance(measures[0][2], dict) or measures[0][2].get("agg") != "count" or not (readings[0].every or readings[0].zero):
        return ""
    states = {went_wrong(str(v)) or went_wrong(c[0]) for c in measures[0][2].get("only") or [] if c[1] == "=" for v in c[2]} - {""}
    said = {w for x in re.findall(r"[a-z]+", plain) if (w := went_wrong(x))}
    end = _IS_SO.search(" ".join(re.sub(r"\b(?:today|yesterday|tonight|now|last|this|aujourd'hui|hier|ce|cette)\b", " ", TIME_WORD.sub(" ", plain)).rstrip(" ?!.").split()))
    if not states or not said & states or not (_ANY_THERE.search(plain) or end is not None and went_wrong(end["state"]) in states):
        return ""
    return text("yes" if sum(readings[0].every.values()) > 0 else "no", french) + " "


# who comes first, as a person says it: (a number of things, any other figure), each (one name, several), each (English, French)
LEADS = {(False, True): (("has the most {what}", "a le plus {de}{what}"), ("have the most {what}", "ont le plus {de}{what}")),
         (True, True): (("has the fewest {what}", "a le moins {de}{what}"), ("have the fewest {what}", "ont le moins {de}{what}")),
         (False, False): (("has the highest {what}", "est en tête ({what})"), ("have the highest {what}", "sont en tête ({what})")),
         (True, False): (("has the lowest {what}", "est le plus bas pour {what}"), ("have the lowest {what}", "sont les plus bas pour {what}"))}


_MOST = re.compile(r"(?:longest|shortest|highest|lowest|biggest|largest|smallest|slowest|fastest|oldest|worst|best)\b")


def leads(names: str, what: str, french: bool, lowest: bool = False, counted: bool = False, many: bool = False) -> str:
    """(0.19.0) "**srv-7** has the highest CPU usage", "**A**, **B** have the most failed jobs". The same words in every answer. `what` empty: nothing names it."""
    what = re.sub(r"\s*\([^()]*\)", "", what)               # (0.19.0) the note in brackets only: "runs (STATUS = FAILED), average per zone" is no number of runs
    counted = counted and bool(what) and not (lowest and not french and not re.search(r"s\b", what))      # ("the fewest jobs", "the lowest revenue")
    said = LEADS[(lowest, counted)][int(many)][int(french)]
    what = what[:1].lower() + what[1:] if len(what) > 1 and what[1:2].islower() and "_" not in what.split(" ")[0] else what
    if not french and _MOST.match(what):                       # "the longest queue", no "highest longest queue"
        return f"{names} {'have' if many else 'has'} the {what}"
    what = what or ("la valeur" if french else "value")
    return f"{names} " + said.format(what=what, de="d\u2019" if norm(what)[:1] in "aeiouyh" else "de ")


def asked(readings: list[Reading], w: Window, french: bool, said: str | None = None, top: int = 0, limit: tuple | None = None, shown: list[Line] | None = None) -> str:
    """(0.15.0) The answer to a question asked of the data themselves, by the code: the figure, or who comes first and the table
    of the others, each against its usual. `said`: the LLM's sentences, when the question asks for a reason. `top`: the lines it asks for.
    `limit`: (">", 80.0, "80%"), only what is over it. `shown`: takes the rows of the table, for its picture (light.picture)."""
    out: list[str] = [said, ""] if said else []

    def over(r: Reading) -> str:
        return text("undated", french) if r.undated else (r.days.replace(" to ", " au ") if french else r.days) or w.label
    for r in [r for r in readings if r.state != "unknown"]:
        name = r.called or r.title                            # (0.18.0) the words the team taught; the source under the answer says what they are
        event = str(limit[2]) if limit is not None and str(limit[2])[:1] == "@" else ""
        what = name if "_" in name.split(" ")[0] else name[:1].upper() + name[1:]
        split = said_by(r.by, french) if r.by else ""
        what += f" {'par' if french else 'by'} {split}" if split and not re.search(rf"\b(?:by|per|par)\s+{re.escape(r.by)}\b|\b(?:by|per|par)\s+{re.escape(split)}\b", name, re.I) else ""
        lines = sorted(r.lines, key=lambda x: (1 if r.lowest else -1) * (x.value or 0.0))
        if limit is not None and lines:
            told, lines = _limited(r, lines, limit, french, w)
            out += [f"{what}: {told}" if sum(x.state != "unknown" for x in readings) > 1 else told, ""]
            if not lines or event in ("@silent", "@failing"):   # (who they are is said: no table of 1 and 1)
                continue
        if len(lines) == 1:
            x = lines[0]
            who = f"**{x.name}**, " if x.name and norm(x.name) not in norm(r.title) and norm(x.name) not in norm(name) and x.name not in ("all", "total") else ""
            out += [f"{what}, {over(r)}: {who}{_beside(point(r, x, french, whole=True)).replace(fig(x.value, r.unit, french), f'**{fig(x.value, r.unit, french)}**', 1)}.", ""]
            continue
        if not lines:                                         # (0.16.1) nothing came back, as in the weeks before: said, never "not enough history"
            out += [none_of([r], what, over(r), french) if r.zero or r.blank else text("quiet" if r.status == "quiet" else "empty", french, what=f"{what}, {over(r)}") + ended([r], french), ""]
            continue
        first = lines[0]
        usual = f" ({text('usually', french)} {fig(first.usual, r.unit, french)})" if first.usual is not None else ""
        same = [x.name for x in lines if fig(x.value, r.unit, french) == fig(first.value, r.unit, french)]
        names, many = first_of([f"**{n}**" for n in same], 3, french), len(same) > 1
        if many:                                           # (as many each: neither is the first alone)
            usual = text("asked_each", french)
        low = r.lowest or limit is not None and str(limit[0])[:1] == "<" and len(lines) > 1 and (first.value or 0.0) <= (lines[-1].value or 0.0)      # (0.19.1) "which desks lost money?": the first of those below 0 is the lowest
        out += [f"{leads(names, r.called, french, low, r.adds and not r.unit, bool(many))}: **{fig(first.value, r.unit, french)}**{usual}." if low or any(x.value for x in lines) else
                text("asked_zero", french), "", f"{what}, {over(r)}{text('in_all', french, n=fig(sum(r.every.values()), r.unit, french)) if r.in_all and r.full and r.every else ''}:", ""]
        marked = any(x.usual is not None and _odd(x) for x in lines[:top or ROWS_SHOWN])
        compared, peaks = any(x.usual is not None for x in lines), r.level and not r.lowest and any(x.peak is not None for x in lines)
        head = [split or text("asked_name", french), text(f"most_{r.most}" if r.most else "average", french) if r.level else r.called.partition(" (")[0] or text("asked_value", french)] + ([text("usually", french)] if compared else []) + (
            [text("peak", french)] if peaks else []) + ([""] if marked else [])
        out += ["| " + " | ".join(h[:1].upper() + h[1:] for h in head) + " |", "|" + "---|" * len(head)]
        if shown is not None:
            shown += lines[:top or ROWS_SHOWN]
        for x in lines[:top or ROWS_SHOWN]:
            cells = [x.name.replace("|", "/"), fig(x.value, r.unit, french)] + ([fig(x.usual, r.unit, french) if x.usual is not None else ""] if compared else []) + (
                [fig(x.peak, r.unit, french) if x.peak is not None else ""] if peaks else [])
            if marked:
                cells.append("**" + (text("new", french) if x.verdict == "new" else by(r, x, french) if x.change is not None else text("asked_odd", french)) + "**" if _odd(x) else "")
            out.append("| " + " | ".join(cells) + " |")
        odd = [f"{x.name} ({text('new', french) if x.verdict == 'new' else by(r, x, french) if x.change is not None else fig(x.value, r.unit, french)})" for x in lines if _odd(x)]
        if odd:
            out += ["", text("asked_unusual", french, what=first_of(odd, 6, french))]
        elif compared:
            out += ["", text("asked_normal", french)]
        if r.nameless is not None and limit is None:
            out += ["", text("asked_nameless", french, by=split or text("asked_name", french).lower(), v=fig(r.nameless.value, r.unit, french) + (
                f" ({text('usually', french)} {fig(r.nameless.usual, r.unit, french)})" if r.nameless.usual is not None else ""))]
        more = max(0, len(lines) - (top or ROWS_SHOWN))
        out += [""] + ([text("asked_more", french, n=more) + (" " + text("asked_left", french, n=r.more) if r.more else ""), ""] if more else [])
    known = [r for r in readings if r.state != "unknown"]
    if any(r.lines for r in known) and not any(x.usual is not None or r.open or r.leaves or r.undated or r.partial for r in known for x in r.lines):
        out += [text("asked_alone", french), ""]
    lost = [r for r in readings if r.state == "unknown"]
    if lost:
        if not known and all(r.status == "empty" for r in lost):      # (0.21.0) said once
            names = list(dict.fromkeys(r.title or "?" for r in lost))
            out += [f"{text('no_data', french)}, {w.label}{' ' if french else ''}: {first_of(names, 5, french)}." + ended(lost, french), ""]
        else:
            out += [("" if known else text("no_values", french) + f", {w.label}.\n\n") + unread(lost, french), ""]
    return "\n".join(out).strip()


OVER = {">": ("above", "au-dessus de"), ">=": ("at or above", "\u00e0 ou au-dessus de"), "<": ("below", "en dessous de"), "<=": ("at or below", "\u00e0 ou en dessous de")}


def _limited(r: Reading, lines: list[Line], limit: tuple, french: bool, w: Window) -> tuple[str, list[Line]]:
    """(0.18.0) "Is there a server above 80%?": (yes or no and how many, the lines that are). Of all the names that were read, not only those kept to show."""
    from supagent.light.asking import within

    event = limit[2] if limit[2][:1] == "@" else ""          # (0.19.0) "which servers are down": said in words, not as a number
    said = "" if event else f"{OVER[limit[0]][int(french)]} {limit[2]}" + (f" {text(f'moment_{r.most}', french)}" if r.most else "")
    if len(lines) == 1 and len(r.every) < 2 and not event:
        yes = within(lines[0].value, limit)
        return f"**{('Oui' if yes else 'Non') if french else ('Yes' if yes else 'No')}**, {'' if yes else 'pas ' if french else 'not '}{said}.", lines
    known = {x.name: x for x in lines}
    every = {**({k: v for k, v in r.every.items() if not set(known) - set(r.every)}), **{k: x.value for k, x in known.items()}}
    every = {k: v for k, v in every.items() if k not in NAMELESS} or every
    some = sorted((known.get(k) or replace(lines[0], name=k, value=v, usual=None, change=None, verdict="", last=None, peak=None, color="", step="") for k, v in every.items() if within(v, limit)),
                  key=lambda x: (1 if limit[0][0] == "<" else -1) * (x.value or 0.0))
    if event == "@down" and (now := [x for x in some if x.last == 0]):      # the ones that are down at this moment, by their names
        more = len(some) - len(now)
        return text("@down_now" + ("s" if len(now) > 1 else ""), french, who=first_of([x.name for x in now], 5, french), n=len(now), of=len(every)) + (text("@down_more", french, n=more) if more else "") + ".", some
    if event == "@down" and not some and len(every) == 1 and next(iter(every)):
        return text("@down_not", french, who=next(iter(every))) + f", {r.days or w.label}.", some
    if event:
        return (text(event, french, n=len(some), of=len(every), who=first_of([f"**{x.name}**" for x in some], 10, french)) if some else text(event + "_none", french, n=len(every))) + f", {r.days or w.label}.", some
    if not some:
        k, v = (min if limit[0][0] == "<" else max)(every.items(), key=lambda x: x[1] or 0.0)
        return text("asked_none_over", french, over=said, most=text("the lowest" if limit[0][0] == "<" else "the highest", french), name=k, v=fig(v, r.unit, french), n=len(every)), []
    return text("asked_some_over" + ("_one" if len(some) == 1 else ""), french, n=len(some), of=len(every), over=said, who=some[0].name, v=fig(some[0].value, r.unit, french)), some


def who_is_down(readings: list[Reading], measures: list[Any], french: bool) -> str:
    """(0.21.0) "The CPU, the memory of the servers of SHOP, any down?": the ones that do not answer now, said before the table. "": the question does not ask it, or they all answer."""
    for r, m in zip(readings, measures):
        if isinstance(m[2], dict) and m[2].get("resource") == "down" and (now := [x.name for x in r.lines if x.name and x.last == 0]):
            return text("@down_now" + ("s" if len(now) > 1 else ""), french, who=first_of(now, 5, french), n=len(now), of=max(len(r.every), len(now))) + ".\n\n"
    return ""


def none_of(readings: list[Reading], what: str, when: str, french: bool) -> str:
    """The source has records, none is what is asked: 0 of a number, none for the highest or an average; with the nearest value of a limit."""
    if blank := sum(r.blank for r in readings):
        return text("asked_blank", french, what=what, when=when, n=fig(float(blank), None, french))
    near = next((r.near for r in readings if r.near), None)
    return text("asked_zero_of" if any(r.adds for r in readings) else "asked_none_of", french, what=what, when=when) + (
        " " + text("asked_nearest", french, name=near[0], v=fig(near[1], None, french)) if near else "")


def without(r: Reading, names: list[str], w: Window, french: bool) -> str:
    """(0.18.0) "Which applications have no failed job?": of all the names there are, the ones that were not read, or the one that has the fewest."""
    have = {norm(k) for k, v in r.every.items() if v}
    none = [n for n in names if norm(n) not in have]
    if none:
        return text("asked_without", french, n=len(none), of=len(names), what=first_of([f"**{n}**" for n in none], 20, french), when=w.label)
    k, v = min(((k, v) for k, v in r.every.items() if k not in NAMELESS), key=lambda x: x[1])
    return text("asked_all_have", french, of=len(names), name=k, v=fig(v, r.unit, french), when=w.label)


def _cited(x: Line, said: str | None) -> bool:
    """A line the LLM's sentences name: the list under them shows it, not another server of the same panel."""
    name = norm(x.name.split(",")[-1].strip()) if x.name else ""
    return bool(said and name) and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", norm(said)) is not None


WHY_FR = [(re.compile(a), b) for a, b in (
    (r"no record in the last (\d+) weeks, by its time column (\S+?)(, nor over .*)?", r"aucun enregistrement depuis \1 semaines, d’après sa colonne de temps \2"),
    (r"slower than the others: it is still being read", "plus lent que les autres, encore en lecture"), (r"not read within (\d+) seconds", r"pas lu en \1 secondes"),
    (r"it takes more than (\d+) seconds, it is read apart", r"il lui faut plus de \1 secondes, il est lu à part"),
    (r"it takes more than (\d+) seconds, ask for it alone or open it", r"il lui faut plus de \1 secondes, demandez-le seul ou ouvrez-le"),
    (r"not read in the time given", "pas lu dans le temps imparti"), (r"its server is too busy.*", "son serveur est trop chargé"),
    (r"its server did not answer in time", "son serveur n’a pas répondu à temps"), (r"its server cannot be reached", "son serveur est injoignable"),
    (r"its data (\S+) is not in the database \(any more\)", r"ses données \1 ne sont pas (ou plus) dans la base"), (r"its server refuses the access", "son serveur refuse l’accès"), (r"you may not see this chart", "vous n’avez pas accès à ce graphique"),
    (r"(\S+) is a text without an exact sub-field \(keyword\): ([\d,]+) records would be read one by one\. Ask a shorter period",
     r"\1 est un texte sans sous-champ exact (keyword) : \2 enregistrements seraient lus un par un. Demandez une période plus courte"),
    (r"you may not query its database", "vous n’avez pas accès à sa base"), (r"the chart is gone", "le graphique n’existe plus"), (r"its dataset is gone", "son jeu de données n’existe plus"),
    (r"their OpenSearch indices are in no database.*", "leurs index OpenSearch ne sont dans aucune base de Superset à laquelle vous avez accès"))]


def why(reason: str, french: bool) -> str:
    """A reason in the language of the answer (the unknown ones as their server wrote them)."""
    if french:
        for rx, said in WHY_FR:
            if rx.fullmatch(reason):
                return rx.sub(said, reason)
    return reason


def ended(some: list[Reading], french: bool) -> str:
    """" Its last record is of 10/04/2026.": why there is nothing."""
    last = {r.ended for r in some if r.ended}
    return " " + text("asked_ended", french, day=last.pop()) if len(last) == 1 else ""


def unread(lost: list[Reading], french: bool) -> str:
    """The panels without a value: the empty ones, then those not read, each reason once, a few names."""
    empty = list(dict.fromkeys(r.title or "?" for r in lost if r.status == "empty"))
    first = text("empty", french, what=first_of(empty, 5, french)) + ended([r for r in lost if r.status == "empty"], french) if empty else ""
    lost = [r for r in lost if r.status != "empty"]
    if not lost:
        return first
    by: dict[str, list[Reading]] = {}
    for r in lost:
        reason = re.sub(r"no OpenSearch database of Superset you may use has the indices .*",
                        "their OpenSearch indices are in no database of Superset you may use", r.reason or r.status)
        by.setdefault(reason, []).append(r)
    parts = []
    for reason, rs in sorted(by.items(), key=lambda x: -len(x[1]))[:3]:
        names = list(dict.fromkeys(r.title or "?" for r in rs))
        parts.append(f"{first_of(names, 2, french)}: {why(reason, french)[:160]}")
    return (first + "\n\n" if first else "") + text("unread", french, what="; ".join(parts))


def quoted(readings: list[Reading], answer: str) -> list[Reading]:
    """The readings an answer takes its figures from (the same figure and, when the panel has several, the same name); one
    that shares a small number by chance is no source. All of them when none is recognised."""
    flat = re.sub(r"(?<=\d)[\s\u00a0\u202f,](?=\d{3}(?!\d))", "", norm(answer)).replace(",", ".")

    def weight(r: Reading, x: Line) -> float:
        if len(r.lines) > 1 and x.name and norm(x.name.split(",")[-1].strip()) not in flat:
            return 0.0
        best = 0.0
        for v in (x.value, x.peak, x.last):
            m = re.match(r"-?[\d.,]+", human(v, r.unit) if v is not None else "")
            figure = m.group(0).replace(",", "").rstrip(".") if m else ""
            if figure and re.search(rf"(?<![\d.]){re.escape(figure)}(?!\d|\.\d)", flat):
                best = max(best, 1.0 if len(re.sub(r"\D", "", figure)) >= 3 else 0.5 if len(figure) > 1 else 0.2)
        return best

    score = [sum(weight(r, x) for x in r.lines) for r in readings]
    most = max(score, default=0.0)
    return [r for r, n in zip(readings, score) if n >= max(0.2, 0.5 * most)] if most else readings


def fig(v: float | None, unit: str | None, french: bool) -> str:
    """A figure for a person: 5.26 min, 1,296; in French 5,26 min, 1 296."""
    out = human(v, unit)
    return out.replace(",", "\u202f").replace(".", ",") if french and v is not None else out


def sources(readings: list[Reading], w: Window, french: bool) -> str:
    """The dashboards the answer comes from, with their links, and the period read."""
    seen: dict[str, str] = {}
    for r in readings:
        if r.system in NAMES:
            name = f"{NAMES[r.system]}, {r.board_title}"
            seen.setdefault(name, f"[{r.board_title}]({board_link(r)}) ({NAMES[r.system]})" if r.link else name)
        else:
            seen.setdefault(f"{r.board_title}|{r.title}|{r.of}", f"{r.title}{', ' + r.of if r.of else ''}" + (f" ({r.board_title})" if r.board_title else ""))
    late = max((r.until for r in readings if r.until), default="")
    moved = next((text("moved", french, start=a, end=b) for r in readings if r.until == late and r.moved for a, _s, b in [r.moved.partition("|")]), "") if late else ""
    apart: dict[str, list[str]] = {}
    for r in readings:
        if r.own:
            apart.setdefault(r.own, []).append(r.title)
    days: dict[str, bool] = {}
    for r in readings:
        if r.days:
            days[r.days] = days.get(r.days, False) or r.open
    whole = "".join(" · " + text("days", french, when=(d.replace(" to ", " au ") if french else d) + (", " + text("days_open", french) if now else "")) for d, now in days.items())
    shown, by_date = list(seen.values()), list(dict.fromkeys(r.dated for r in readings if not r.undated))      # (two dates of one index: "opened or closed")
    if no_date := [r for r in readings if r.undated]:
        whole += " \u00b7 " + text("undated_all" if len(no_date) == len(readings) else "undated_some", french, what=first_of([r.title.rpartition(" in ")[2].split(" ")[0] for r in no_date], 3, french))
    if any(r.partial and r.system in ("field", "metric") for r in readings):
        whole += " \u00b7 " + text("not_compared", french)
    return (f"{text('source', french)}: " + first_of(shown, 5, french) +
            ("" if len(no_date) == len(readings) and readings else f" · {period(w, french)}") + (f", {text('dated by', french, field=(' et ' if french else ' and ').join(by_date))}" if by_date and all(by_date) and (len(by_date) == 1 or len(shown) == 1 and len(by_date) == 2) else "") + (f" · {basis(readings, french)}" if basis(readings, french) else "") + (f" · {'données jusqu’au' if french else 'data until'} {late}{moved}" if late else "") + whole +
            "".join("\n\n" + text("own", french, when=when(own, french), what=first_of(names, 6, french)) for own, names in apart.items()))


def when(own: str, french: bool) -> str:
    """The period of figures read over another one than asked, in the language of the answer."""
    if not french:
        return own
    for a, b in (("the dashboard's own period, ", "la période propre au tableau de bord, "), ("its last records, up to ", "ses derniers enregistrements, jusqu’au "), ("all its records", "tous ses enregistrements")):
        own = own.replace(a, b)
    return own


def board_link(r: Reading) -> str:
    """A panel's link without the panel: the whole dashboard."""
    return re.sub(r"[?&]viewPanel=[^&#]*", "", r.link or "")


def table(readings: list[Reading], french: bool = False) -> dict[str, Any]:
    """Every figure read, for the page's table (Excel and CSV): one row per series, the unusual first."""
    rows: list[list[Any]] = []
    for r in sorted(readings, key=lambda r: RANK[r.state]):
        for x in r.lines:
            state = {"high": "HIGH", "low": "LOW", "new": "NEW", "better": "better"}.get(x.verdict, "") or \
                ({"bad": "ALERT", "warn": "WARNING"}.get(x.color, "") or ("normal" if x.verdict == "normal" else ""))
            rows.append([r.title, x.name or r.title, human(x.value, r.unit), human(x.usual, r.unit) if x.usual is not None else "",
                         f"{x.change:+.0f}%" if x.change is not None else "", state,
                         f"{human(x.peak, r.unit)} {x.peak_at}".strip() if x.peak is not None and x.peak_at else "", r.board_title])
        if not r.lines:
            rows.append([r.title, "", "", "", "", r.reason or r.status, "", r.board_title])
    columns = ["Panneau", "Série", "Valeur", "Habituel", "Écart", "État", "Pic", "Tableau de bord"] if french else \
        ["Panel", "Series", "Value", "Usual", "Change", "State", "Peak", "Dashboard"]
    return {"columns": columns, "rows": rows, "title": "Figures read" if not french else "Chiffres lus"}


def today(d: dt.datetime) -> str:
    return f"{d:%A %d %B %Y, %H:%M}"


def method(last: dict[str, Any], french: bool) -> str:
    """(0.14.3) How the usual values were made and what is called unusual, from what the last answer did: written by the code, the
    LLM was never told the rule."""
    from supagent.sources import USUAL_MIN_CHANGE

    done, days, no = ((last.get("basis") or {}).get(k) or [] for k in ("weeks", "days", "none"))
    out = [text("method_days" if days and not done else "method", french)]
    if last.get("period") and (done or days):
        a, b, label, _named = last["period"]
        start, end = dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b)
        w = Window(start, end, label, bool(_named))
        moments = [w.before(k).end for k in range(1, 5)] if done else [x.end for x in w.days_before()]
        out += ["", text("method_last", french, period=f"{label}, {start:%d/%m %H:%M} {text('to', french)} {end:%d/%m %H:%M}",
                         when=", ".join(f"{d:%d/%m}" for d in moments))]
    out += ["", text("method_rule", french, change=round(100 * USUAL_MIN_CHANGE))]

    def some(names: list[str]) -> str:
        return first_of(names, 6, french)
    if done or days:
        out += ["", text("method_done", french, what=some(done + days))] + ([text("method_not", french, what=some(no))] if no else []) + ["", text("method_where", french)]
    return "\n".join(out)
