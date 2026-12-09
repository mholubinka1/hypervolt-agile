# hypervolt-octopus-scheduler

A scheduler that reads Octopus Agile or Go electricity prices and pushes a live charging schedule to a Hypervolt EV charger, so the car charges during the cheapest windows.

## Language

**Octopus prices**:
Electricity unit prices published by Octopus Energy for the account's active tariff (Agile or Go), used as the raw input to schedule building.
_Avoid_: Agile prices (when the tariff could be Go), tariff rates, unit rates

**Agile prices**:
Octopus prices for the Agile tariff, published as half-hourly slots that change every day.
_Avoid_: tariff rates, unit rates

**Go prices**:
Electricity unit prices for the Octopus Go tariff, published as a few long windows (one cheap overnight window, a standard rate otherwise).
_Avoid_: off-peak rate, night rate

**Price** (`Price`):
A single half-hourly price period from Octopus, with a value excluding VAT and a validity window (`valid_from`/`valid_to`).
_Avoid_: rate, tariff slot

**Charging period**:
One half-hourly slot counted toward the configured total charge duration.
_Avoid_: time slot, block

**Charge session** (`ChargeSession` / `HypervoltSession`):
A contiguous window of one or more merged charging periods, with a start/end time and an average price per kWh, pushed to the charger as part of a schedule.
_Avoid_: window, slot, charge window

**Schedule**:
The ordered set of charge sessions currently pushed to the charger, rebuilt each update cycle from the latest Octopus prices.
_Avoid_: plan, timetable

**Poll cycle**:
One iteration of the scheduler's main loop (`poll_every_secs`), distinct from the less-frequent price update cycle (`update_every_mins`).
_Avoid_: tick, loop iteration

**Session clock offset**:
A small buffer trimmed from each charge session's start and end (`SESSION_CLOCK_OFFSET_MINS`) to allow for clock drift between the app and the charger.
_Avoid_: buffer, margin

## Charger State

**Lock status** (`LockStatus`: `unlocked`, `pending_lock`, `locked`):
Whether the charger currently permits charging, as driven by the scheduler.
_Avoid_: charger status

**Charging mode** (`ChargingMode`: `boost`, `eco`, `super_eco`):
The charger's native power-delivery mode, independent of scheduling.
_Avoid_: power mode, eco setting

**Activation mode** (`ActivationMode`: `plug_and_charge`, `schedule`, `octopus`, `ultra`):
The charger's source of charging instructions. In `ultra` (Hypervolt Ultra, reported as `type: "axle"`) the energy provider owns its own sessions, so the app stands down.

**Release state** (`ReleaseState`: `DEFAULT`, `RELEASED`):
The record of user cancellation: after a user stops a charge in the Hypervolt app, the scheduler holds back from re-locking until the car is re-plugged.
_Avoid_: cancelled, override

**Car plugged**:
Whether a vehicle is currently connected to the charger.
_Avoid_: vehicle connected, car connected

## LED Theme Control

**LED Theme**:
The resolved answer to "what should the LEDs show right now": an LED Effect to display, or nothing (LEDs fully off). A displayed theme always shows at full brightness, and whether it displays depends on its display gate.
_Avoid_: LED state, lighting mode, brightness

**LED Effect**:
The visual pattern applied to the charger's LEDs, either a built-in effect the firmware renders by name (e.g. `halloween_mode`) or a `steady_array` of 51 RGB values the app sends itself.
_Avoid_: LED pattern, colour scheme

**Active-until**:
The instant a resolved LED Theme is expected to stop applying, or `None` when its source has no firm end. It is advisory only and used solely for the theme-transition log.
_Avoid_: expiry, deadline, TTL

**Custom theme**:
An LED Effect backed by a static colour YAML file in the repo's `themes/` directory, mapped to a year-agnostic date window. It is opt-in: listing it in `config.yml` activates it.
_Avoid_: custom effect, theme file, led_effects

**LED Theme Extension**:
An operator-registered Python module implementing the `LedThemeProvider` protocol, resolving a theme dynamically (e.g. from a sports fixtures API). Each extension has its own isolated config and no coupling to other extensions.
_Avoid_: LED plugin, dynamic theme

**Charger LED map**:
The canonical record of where each of the 51 LEDs sits on the charger face, in millimetres from the body's top-left corner, plus its region. It is maintained in `charger_led_map.json` and every theme's colours are designed against it.
_Avoid_: LED layout, position file, calibration map, exporting

**Priority stack**:
The authority order for which LED Theme applies when several sources match: registered extensions beat custom themes, which beat built-in presets. A second, fallback pass runs only when the first finds nothing.
_Avoid_: resolution order, precedence

**Always-on theme**:
A resolved LED Theme that displays for its whole active window regardless of charge or plug state. The opposite is a charging-gated theme, which displays only while a car is actively charging.
_Avoid_: persistent theme, forced theme

**Match window**:
The interval in which a Saints FC match-day theme outranks all other themes, from 30 minutes before kick-off until three hours after. It is unioned across every Southampton fixture on that local date, and a fixture with an unknown kick-off time contributes none.
_Avoid_: fixture window, game window

## Dynamic Charging Threshold

**Behaviour Provider** (`BehaviourProvider`):
The generalised name for an operator-registered extension kind, loaded through the same mechanism as LED Theme Extensions, identified by its own marker method (e.g. `get_threshold()`).
_Avoid_: ThresholdProvider, generic extension

**Dynamic charging threshold**:
A PHEV-only, opt-in threshold recomputed from local fuel price and the vehicle's MPG, complementing the static `price_limit_incl_vat` value. The effective limit is the lower of the two, so the dynamic threshold can only make charging more conservative.
_Avoid_: fuel-aware threshold, smart threshold

**Breakeven price per kWh**:
The electricity price at which a mile costs the same on electric as on fuel. The dynamic charging threshold is this value discounted by a fixed 20% margin.
_Avoid_: parity price, equivalent price

**Fuel threshold record** (`fuel_price_threshold` row):
A timestamped snapshot of the fuel price, dynamic threshold and effective limit, written to the operator's MariaDB database for the Grafana dashboard. It never gates scheduling, and a database failure only drops that row.
_Avoid_: threshold log, price history

## Boundaries

**Octopus client** (`OctopusClient`):
Talks to the Octopus Energy API to fetch Octopus prices and resolve the account's timezone from postcode.
_Avoid_: Agile client, Octopus API wrapper

**Hypervolt client**:
Talks to the Hypervolt charger over REST and WebSocket to read state and push schedules and lock commands.
_Avoid_: charger API, charger client

**Charger-local timezone**:
The timezone the charger operates in, derived from the Octopus account postcode. Prices and schedules are held in UTC internally and converted to this timezone only at the charger boundary or for display.
_Avoid_: local time
