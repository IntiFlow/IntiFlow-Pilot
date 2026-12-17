<p align="center"><img src="custom_components/intiflow_pilot/brand/logo.png" alt="IntiFlow Pilot Logo" width="220"/></p>

# IntiFlow Pilot

**IntiFlow Pilot** (`intiflow_pilot`) est une intégration **Home Assistant** conçue pour piloter automatiquement vos appareils électriques (chauffe-eau, radiateurs, pompe à chaleur, borne de recharge, pompe de piscine…) afin de consommer au maximum votre **surplus d'énergie solaire** tout en protégeant votre matériel et votre facture d'électricité.

---

## Comment ça marche (pour débuter simplement)

Imaginez que vos panneaux solaires produisent **3 000 W** d'électricité, mais que votre maison n'en consomme que **1 100 W** à cet instant précis. Les **1 900 W** restants partent vers le réseau électrique public : c'est ce qu'on appelle le **surplus solaire**.

Plutôt que de laisser cette énergie partir sur le réseau (souvent peu rémunérée ou non valorisée selon votre contrat), **IntiFlow Pilot** surveille en continu votre compteur, vérifie vos règles horaires et tarifaires, puis allume vos appareils dans l'ordre de priorité que vous avez choisi.

À l'inverse, si un nuage passe et que le surplus disparaît, l'intégration attend un court instant (pour éviter d'éteindre et rallumer un appareil toutes les 10 secondes) avant de couper l'équipement si le manque d'énergie se confirme.

---

## Vocabulaire essentiel

Voici les termes clés utilisés dans l'interface et la documentation, expliqués simplement :

* **Surplus solaire** : l'électricité produite par vos panneaux photovoltaïques qui n'est pas consommée immédiatement par le reste de la maison et qui est injectée vers le réseau.
* **Soutirage vs Injection** :
  * **Soutirage** : vous achetez / prenez de l'électricité sur le réseau (quand la maison consomme plus que ce que produisent le solaire et la batterie).
  * **Injection** : vous envoyez l'excédent de production solaire vers le réseau.
* **Puissance réseau lissée (`smoothing_window_s`)** : la puissance mesurée au compteur peut bouger très vite (un nuage, un frigo qui démarre). Le **lissage** calcule une moyenne glissante sur quelques secondes pour ignorer les micro-variations et éviter les décisions nerveuses.
* **Surplus solaire virtuel** : quand un appareil piloté par IntiFlow Pilot est déjà allumé grâce au surplus, sa propre consommation est réintégrée dans le calcul afin que le moteur sache combien de surplus réel était disponible avant l'allumage de cette charge.
* **Hystérésis (`p_start_w` et `p_stop_w`)** : deux seuils différents pour éviter qu'un appareil ne clignote autour d'une valeur unique :
  * **`p_start_w` (Seuil de démarrage)** : surplus minimum nécessaire pour **allumer** l'appareil (ex. `1500 W`).
  * **`p_stop_w` (Seuil d'arrêt)** : seuil auquel on décide d'**éteindre** l'appareil. Une valeur négative (ex. `-200 W`) signifie qu'on tolère de prendre jusqu'à `200 W` sur le réseau avant de couper.
* **Temporisations anti-bagottement (`t_confirm_on_s`, `t_confirm_off_s`, `t_min_on_s`, `t_min_off_s`)** : des minuteurs de sécurité qui empêchent un relais ou un moteur de s'allumer et s'éteindre trop souvent :
  * **`t_confirm_on_s`** : durée pendant laquelle le surplus doit rester suffisant **avant** d'allumer.
  * **`t_confirm_off_s`** : durée pendant laquelle le manque de surplus doit durer **avant** d'éteindre.
  * **`t_min_on_s`** : durée minimale pendant laquelle l'appareil reste allumé une fois démarré.
  * **`t_min_off_s`** : temps de pause obligatoire après un arrêt avant de pouvoir redémarrer.
* **Priorité (`priority`)** : un classement numérique (`1`, `2`, `3`…). Plus le chiffre est petit (`1` = priorité maximale), plus l'appareil est servi en premier quand du surplus apparaît.
* **HP / HC (Heures Pleines / Heures Creuses) & EDF Tempo** : des tarifications où le prix du kWh varie selon l'heure de la journée ou la couleur du jour (Bleu, Blanc, Rouge). IntiFlow Pilot peut forcer la marche pendant les périodes avantageuses ou bloquer l'automatisation sur surplus lors des jours rouges.
* **Créneaux de 15 minutes (`96 créneaux / jour`)** : chaque journée est découpée en 96 tranches de 15 minutes (`00:00` à `23:45`). Pour chaque tranche, vous pouvez choisir :
  * **Auto Surplus** : pilotage automatique selon le surplus solaire disponible.
  * **Forcé ON (`force_on`)** : marche forcée (pratique par exemple en Heures Creuses).
  * **Bloqué (`blocked`)** : interdiction d'allumer l'équipement sur cette plage horaire.

---

## Fonctionnalités clés

* **Arbitrage multi-équipements par priorité** : répartition dynamique du surplus solaire selon le rang de priorité de chaque appareil.
* **Anti-oscillation complet** : seuils `p_start_w` / `p_stop_w`, lissage exponentiel (EMA) de la puissance réseau, temporisations de confirmation et durées minimales de marche/arrêt.
* **Compteur de surplus virtuel** : prise en compte de la puissance des charges déjà pilotées pour éviter les cycles « yoyo ».
* **Monophasé et triphasé** : prise en charge d'un capteur unique ou de plusieurs capteurs de phase (`L1` / `L2` / `L3`) ainsi que de plusieurs relais ou capteurs de puissance par équipement.
* **Gestion tarifaire HP/HC & EDF Tempo** : adaptation possible selon l'état tarifaire (forçage en Heures Creuses / Tempo Bleu, blocage du surplus en jour Tempo Rouge).
* **Planification hebdomadaire sur 7 × 96 créneaux** : programmation fine par quart d'heure avec préréglages rapides et carte visuelle dédiée (`intiflow-schedule-card`).
* **Partage avec batterie domestique** : possibilité d'autoriser ou non l'utilisation de la puissance de charge batterie au-dessus d'un pourcentage minimal de charge (`SoC`).

---

## Configurations conseillées par type d'appareil

Pour débuter sans risque, utilisez ces repères selon le type d'équipement. Les trois niveaux correspondent à :
* **Min.** : réactivité maximale (idéal pour les tests ou une météo très stable ; à éviter sur les moteurs et compresseurs).
* **Optimal** : meilleur équilibre au quotidien entre valorisation du solaire et durée de vie de l'appareil.
* **Max.** : protection renforcée (ciel très changeant avec passages nuageux fréquents, ou matériel sensible).

| Type d'appareil | `t_confirm_on_s` (Allumage) | `t_confirm_off_s` (Arrêt) | `t_min_on_s` (Marche min.) | `t_min_off_s` (Arrêt min.) | Explication & conseil pratique |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Chauffe-eau électrique (résistance pure)** | `15` / **`45`** / `120` s | `30` / **`90`** / `180` s | `60` / **`180`** / `600` s | `60` / **`120`** / `300` s | Résistance chauffante simple : tolère bien les cycles courts, le réglage *Optimal* suffit largement. |
| **Radiateur électrique / Sèche-serviettes** | `15` / **`30`** / `90` s | `30` / **`60`** / `180` s | `60` / **`180`** / `300` s | `60` / **`120`** / `300` s | Chauffage résistif sans pièce mobile : réactif et sans usure mécanique. |
| **Borne / Recharge VE (mono ou triphasé)** | `30` / **`90`** / `180` s | `60` / **`120`** / `300` s | `300` / **`600`** / `900` s | `180` / **`300`** / `600` s | Évite de multiplier les démarrages/arrêts du chargeur de la voiture. |
| **Pompe de filtration piscine** | `60` / **`120`** / `300` s | `90` / **`180`** / `300` s | `600` / **`1200`** / `1800` s | `300` / **`600`** / `900` s | Protège le moteur électrique et les démarrages successifs. |
| **Pompe à chaleur (PAC) / Climatisation** | `120` / **`180`** / `300` s | `120` / **`180`** / `300` s | `900` / **`1200`** / `1800` s | `600` / **`900`** / `1200` s | **Crucial** : un compresseur a besoin de cycles longs et de pauses pour ne pas s'abîmer. |
| **Ballon thermodynamique** | `90` / **`150`** / `240` s | `120` / **`180`** / `300` s | `900` / **`1200`** / `1800` s | `600` / **`900`** / `1200` s | Fonctionne avec une mini-pompe à chaleur : appliquez les mêmes précautions que pour une PAC. |
| **Petits chargeurs / Appareils d'appoint** | `10` / **`30`** / `60` s | `20` / **`45`** / `120` s | `60` / **`180`** / `300` s | `60` / **`120`** / `180` s | Convient aux charges légères où l'on souhaite profiter des moindres excédents. |

### Réglage conseillé du lissage global (`smoothing_window_s`)

* **Phase de test / réglage :** `5` à `10 s` (réaction rapide pour observer le comportement).
* **Usage normal recommandé :** `20` à `30 s` (bon compromis anti-nuages).
* **Journée très nuageuse :** `45` à `60 s` (filtre davantage les variations rapides).

---

## Services disponibles dans Home Assistant

* `intiflow_pilot.set_manual_override` : force un équipement en marche (`on`), à l'arrêt (`off`) ou le repasse en automatique (`none`), avec une durée optionnelle en minutes (`0` = permanent jusqu'au prochain changement).
* `intiflow_pilot.set_schedule_slots` : modifie une plage de créneaux de 15 minutes (`0` à `95`) pour un jour donné (`0` = Lundi à `6` = Dimanche) avec l'action souhaitée (`force_on`, `auto_surplus`, `blocked`).
* `intiflow_pilot.apply_schedule_preset` : applique un profil type sur les 7 jours de la semaine (`all_surplus`, `offpeak_night_surplus_day`, `all_blocked`).

---

## Ajouter la carte de planification (`intiflow-schedule-card`)
![Grille hebdomadaire IntiFlow Pilot](docs/schedule-card.png)

Après l'installation et le redémarrage de Home Assistant, l'intégration copie automatiquement la carte dans `/config/www/intiflow-schedule-card/intiflow-schedule-card.js` et enregistre la ressource Lovelace.

Ajoutez une carte **Manuelle** (YAML) dans votre tableau de bord :

```yaml
type: custom:intiflow-schedule-card
entity: sensor.intiflow_pilot_cumulus_test_decision
```

> **Astuce :** sur tablette et mobile, vous pouvez glisser le doigt directement sur la grille grâce à la prise en charge native des *Pointer Events* (`touch-action: none`).

---

## Exemple concret : 2 équipements par ordre de priorité

* **Priorité `1` — Chauffe-eau électrique (résistance pure)** :
  * `p_start_w: 1500`, `p_stop_w: -200`, `p_nominal_w: 2000`
  * `t_confirm_on_s: 45`, `t_confirm_off_s: 90`, `t_min_on_s: 180`, `t_min_off_s: 120`
* **Priorité `2` — Radiateur électrique d'appoint** :
  * `p_start_w: 1000`, `p_stop_w: -150`, `p_nominal_w: 1000`
  * `t_confirm_on_s: 30`, `t_confirm_off_s: 60`, `t_min_on_s: 180`, `t_min_off_s: 120`

Avec `smoothing_window_s: 30`, le chauffe-eau est servi en premier dès que le surplus dépasse `1 500 W`. Le radiateur ne démarre que lorsqu'un excédent suffisant reste disponible.

---

## Dépannage rapide (raisons de décision)

L'état du capteur `sensor.*_decision` indique précisément pourquoi un équipement est allumé ou coupé :

| Raison (`state`) | Signification |
| :--- | :--- |
| `surplus_allocated` | Le surplus solaire est suffisant : la charge est autorisée à fonctionner. |
| `surplus_confirm_on_wait` | Le surplus dépasse `p_start_w`, en attente de la fin de `t_confirm_on_s`. |
| `surplus_confirm_off_wait` | Le surplus est repassé sous `p_stop_w`, en attente de la fin de `t_confirm_off_s`. |
| `surplus_min_on_hold` | Maintien forcé en marche tant que `t_min_on_s` n'est pas écoulé. |
| `surplus_min_off_hold` | Pause obligatoire tant que `t_min_off_s` n'est pas écoulé. |
| `surplus_insufficient` | Surplus insuffisant (ou retenu par un équipement de priorité supérieure). |
| `schedule_blocked` | Le créneau de 15 minutes actif est réglé sur `blocked`. |
| `schedule_force_on` | Le créneau de 15 minutes actif est réglé sur `force_on`. |
| `tariff_red_blocked` | Jour EDF Tempo Rouge avec blocage du surplus activé. |
| `tariff_hc_force_on` | Heures Creuses actives avec forçage HC activé. |
| `manual_override` | Forçage manuel actif (`on` ou `off`). |
| `safety_or_unavailable` | Sécurité déclenchée ou capteur réseau / actionneur indisponible. |
