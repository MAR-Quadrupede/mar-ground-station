# M.A.R. — Ground Station (`mar-ground-station`)

Nodo operativo da campo: Raspberry Pi 3/4 + **DietPi** + HAT **Waveshare SX1262 (868 MHz)**.

Intermedia i dispositivi di comando (`mar-mobile`, `mar-dashboard`) e il rover.  
In modalità **AUTO** usa **LoRa come main link** e l’IP come fallback. Servizio **headless** (REST + WebSocket).

Documentazione protocollo completa: [`../LORA_GROUND_LINK.md`](../LORA_GROUND_LINK.md).  
Hardware HAT: [`HARDWARE_SETUP.md`](HARDWARE_SETUP.md).  
Architettura di sistema: [`../ARCHITECTURE.md`](../ARCHITECTURE.md).

---

## Architettura dual-transport

```
                       ┌──────────────────────────────────────────────┐
                       │   DISPOSITIVO COMANDANTE / OPERATORE        │
                       │   (mar-mobile, mar-dashboard)                │
                       └──────────────────────┬───────────────────────┘
                                              │ Wi-Fi AP (192.168.42.1)
                                              │ o Cavo Ethernet
                                              ▼
                    ┌────────────────────────────────────────────────────┐
                    │      M.A.R. GROUND STATION (RPi 3/4 - DietPi)     │
                    │                                                    │
                    │  [REST API HTTP:8000]    [WebSocket Server:8765]   │
                    │  [Commander Watchdog]    [State & Metrics Store]   │
                    │                                                    │
                    │           DualTransportRouter & Arbitrator         │
                    └─────────────────┬──────────────────┬───────────────┘
                                      │                  │
                [MAIN LINK PRIMARIO]  │                  │ [FALLBACK TRASPARENTE]
            Link Radio LoRa 868 MHz   │                  │ Connessione IP (Rete/LAN)
            (Waveshare SX1262)        │                  │ (mar-gateway:8765)
                                      ▼                  ▼
                       ┌──────────────────────┐  ┌──────────────────────┐
                       │ Waveshare SX1262 HAT │  │  mar-gateway:8765    │
                       │ (RF 868.0 MHz)       │  │  (IP / Tailscale)    │
                       └──────────────┬───────┘  └──────────────┬───────┘
                                      │                         │
                                      └────────────┬────────────┘
                                                   ▼
                                    ┌─────────────────────────────┐
                                    │    ROVER — mar-gateway/MQTT │
                                    └─────────────────────────────┘
```

### Caratteristiche

1. Hotspot `MAR-GROUND-STATION` (`192.168.42.1`) — nessuna SIM/router esterni.
2. LoRa 868 MHz **primario** in AUTO; IP fallback trasparente.
3. Endpoint compatibili: WS `8765`, REST `8000`.
4. E-STOP dual-broadcast (IP + LoRa ×3 @ 25 ms).
5. Commander watchdog **1.5 s** in moto → `STOP`.
6. Headless: niente UI web statica; client = mobile/dashboard.
7. Duty-cycle tracking ETSI 1%.

### Modalità transport

| Mode | Comportamento |
| :--- | :--- |
| `AUTO` | LoRa se vivo, altrimenti IP |
| `FORCE_LORA` / `FORCE_IP` | Forzato |
| Comandi normali | Solo transport attivo |
| ESTOP | Sempre entrambi |

Cambio: `POST /api/transport` o WS `SET_TRANSPORT`.

---

## Endpoint

### REST `:8000`

| Metodo | Path | Funzione |
| :--- | :--- | :--- |
| GET | `/`, `/health` | Health |
| GET | `/api/status` | Snapshot + RF/IP/commander metrics |
| GET | `/api/telemetry` | Ultimo snapshot rover |
| POST | `/api/command` | `{cmd, param?}` |
| POST | `/api/estop` | Emergenza |
| POST | `/api/transport` | `{mode}` |

### WebSocket `:8765`

Inbound: `HEARTBEAT`/`PING`, `MOTION_CMD`, `ESTOP`, `SET_TRANSPORT`.  
Outbound: `mar/groundstation/status|telemetry|transport`, eventi safety.

Esempio:

```json
{"type":"MOTION_CMD","data":{"cmd":"FORWARD","param":"50"}}
{"type":"ESTOP"}
```

Default fallback IP rover: `192.168.42.100:8765` (`config.py`).

---

## Installazione su DietPi

1. Flash DietPi su microSD; montare HAT SX1262 **con antenna**.
2. Clona e provisiona:

```bash
git clone https://github.com/MAR-Quadrupede/mar-ground-station.git /opt/mar-ground-station
cd /opt/mar-ground-station
sudo ./scripts/setup_dietpi.sh
```

Lo script abilita UART/SPI, dipendenze, hotspot `hostapd`/`dnsmasq`, unit `mar-ground-station.service`.

Ponticelli UART vs SPI: [`HARDWARE_SETUP.md`](HARDWARE_SETUP.md).

---

## Utilizzo sul campo

1. Accendi la GS (5 V ≥ 2.5 A).
2. Collega il comandante al Wi‑Fi `MAR-GROUND-STATION`.
3. Avvia `mar-mobile` profilo **`field`** oppure punta la dashboard a:
   - `ws://192.168.42.1:8765`
   - `http://192.168.42.1:8000`
4. Verifica `curl http://192.168.42.1:8000/health`.
5. Sul rover: `LORA_ENABLED=true` + HAT montato.
6. Prova STOP / FORWARD / ESTOP; video su IP (`:30080`), non su LoRa.

Dettaglio checklist e frame radio: [`../LORA_GROUND_LINK.md`](../LORA_GROUND_LINK.md).

---

## Radio e protocollo (sintesi)

Downlink tipico (~1 Hz):

```text
[IMU] R:  1.2° P: -0.5° | [LiDAR] Fr:138cm | [US]  14cm | [BATT] 16.2V || PATROL_FORWARD [...]
```

Uplink: `ESTOP`, `CMD:FORWARD,50`, `CMD:STOP`, `CMD:TURN_*`, …  
Backend: `auto` → SX1262 UART/SPI / `simulated`.

### Video per l’app mobile

`GET /api/camera/{left|right}` su HTTPS `8000` richiede il Bearer token operatore. La GS preleva gli snapshot JPEG dal rover sul NodePort interno `30080`; l’app non contatta il rover direttamente.

### Strumenti di collaudo sul Mac

- `python3 scripts/watch_station.py --ca /percorso/CA.pem`: monitor HTTPS in sola lettura. Mostra l’ultimo comando visto dalla GS e il tempo della richiesta di stato Mac–GS, non una conferma del rover.
- `python3 scripts/simulate_station.py --help`: simulatore HTTPS/WSS separato (`aiohttp`), senza accesso a rover, radio o motori. Usa certificati dedicati e imposta `MAR_SIM_KEY` con una chiave temporanea distinta da quella reale. Si avvia di default su loopback; per iPhone scegli esplicitamente l’IP LAN del Mac.
- `/api/simulator/rearm` esiste solo nel simulatore. Non è un percorso di riarmo per il rover reale.

---

## Diagnostica e test

```bash
/opt/mar-ground-station/venv/bin/python scripts/test_radio_link.py
python tests/run_tests.py
```

---

## Struttura

```text
mar-ground-station/
├── groundstation/
│   ├── main.py
│   ├── config.py
│   ├── core/          # state_store, watchdog, command_queue
│   ├── radio/         # SX1262, protocol, duty_cycle, factory
│   ├── transport/     # DualTransportRouter, IP client
│   └── server/        # REST + WebSocket hub
├── scripts/
├── systemd/
├── tests/
├── HARDWARE_SETUP.md
└── README.md
```
