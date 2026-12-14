# Auto Garage Rewards

[![Build .wotmod](https://github.com/ImMesya/AutoGarageRewards/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/ImMesya/AutoGarageRewards/actions/workflows/build.yml)

Auto Garage Rewards automatically collects eligible rewards in the World of Tanks Garage. Choose which sources to collect, see confirmed claims in the Notification Center, and review collection totals and recent claims for your account.

## Install

1. Close World of Tanks.
2. Download `autogaragerewards.collector_2.1.4.wotmod` from [GitHub Releases](https://github.com/ImMesya/AutoGarageRewards/releases) and copy it into `mods/2.4.2.1/` in your WoT EU client folder. Remove any older Auto Garage Rewards package from that folder.
3. If upgrading from Auto Points of Duty, remove `autopointsofduty.collector_*.wotmod`. Disable overlapping Tour of Duty, pet, or crew reward mods to avoid competing claims.
4. Install [ModsList API](https://github.com/wot-public-mods/mods-list) if it is not already present. Enter the Garage and look for the startup message in the Notification Center. Open **Modifications list → Auto Garage Rewards** in the Garage footer to adjust individual reward sources or select the **Reward history** tab.

The settings window and the collector are included in the same package. Settings and per-account history are stored locally in `autogaragerewards.collector` under the World of Tanks preferences folder.

Automatic collection and all reward sources are enabled by default. Collection notifications are off by default. The startup message appears when you enter the Garage. Updates preserve saved choices.

The mod follows the game client's language. Settings, notifications, and history are available in English, Russian, Ukrainian, Polish, German, French, Spanish, Czech, Italian, and Portuguese. Other client languages use English.

## Screenshots

| Modifications list | Startup notification |
| --- | --- |
| ![Auto Garage Rewards in the Modifications list](docs/images/modifications-list.png) | ![Startup message in the Notification Center](docs/images/startup-notification.png) |

| Settings | Reward history with sample entries |
| --- | --- |
| ![All reward sources enabled and collection notifications off](docs/images/settings.png) | ![Reward totals and recent sample claims](docs/images/reward-history.png) |

## Reward sources

| Source | What it collects |
| --- | --- |
| Tour of Duty | Earned clan mission rewards. The mod checks on entering the Garage, including after battle, and when the game signals an available reward. The previous cycle is collected first. |
| Crew post-progression | Universal Crew Manuals, which stay in your Depot. |
| Companion | Available gifts from your active companion and its interaction bonus when the pet is visible and eligible. Each has a setting. |
| Battle Pass | Earned Elite Path vouchers. Other Battle Pass rewards are left for you to choose. |
| Advent Calendar | Available **free** doors, oldest first. |
| Holiday Ops villages | Resources from your village and up to two players marked as best friends in the event. Each source has a setting. |
| Holiday Ops collection and cat | Unclaimed collection milestones and earned Ferdinand Gift Sacks. Each source has a setting. |
| Gift Terminal | Exchanges existing tokens one at a time. Enabled by default. Switch it off in settings to keep your tokens. |

The mod checks rewards when you enter the Garage, including after battle. Tour of Duty, Crew Manuals, Elite Path vouchers, companion rewards, Holiday Ops collection milestones, Ferdinand Gift Sacks, and Gift Terminal tokens also respond to game updates. The Advent Calendar and village resources use periodic checks for daily resets and cooldowns.

Turn on **Collection notifications** to show confirmed claims in the Notification Center. The history window shows totals from this installation and the 30 most recent entries for the current account. Totals count items for books and vouchers and successful collection actions for grouped rewards such as villages and collection milestones.

## Build from source

Run the build with CPython 2.7 to match the WoT client:

```sh
python2.7 build.py
```

On Windows, use `py -2.7 build.py` if CPython 2.7 is registered with the Python Launcher. The package is written to the repository root.

GitHub Actions builds and verifies the same package. Successful runs include the `.wotmod` in the **Auto-Garage-Rewards** artifact.

If something fails, look for `AutoGarageRewards` in your client's `game.log`.

## License

[MIT](LICENSE)
