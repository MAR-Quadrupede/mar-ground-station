# M.A.R. — Ground Station (`mar-ground-station`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform: DietPi](https://img.shields.io/badge/Platform-DietPi%20%7C%20RPi%203%2F4-green.svg)](https://dietpi.com)
[![Radio: LoRa 868MHz](https://img.shields.io/badge/Radio-LoRa%20868.125MHz%20(SX1262)-orange.svg)](https://www.waveshare.com/wiki/SX1262_868M_LoRa_HAT)

La **Ground Station M.A.R.** è il nodo operativo da campo della piattaforma robotica autonoma **M.A.R.** (Modello Autonomo Robotico). 

Funge da intermediario e server centrale autonomo tra i dispositivi di comando ("Comandante": Smartphone con `mar-mobile`, Laptop con `mar-dashboard`, o qualsiasi browser web) e il robot quadrupede.

---

## Architettura a Doppio Trasporto (Dual-Transport Fallback)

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
                    │           Dual-Transport Router & Arbitrator       │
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
                                                   │
                                                   ▼
                                    ┌─────────────────────────────┐
                                    │    ROVER QUADRUPEDE M.A.R.   │
                                    │  (mar-gateway & Bus MQTT)   │
                                    └─────────────────────────────┘
```

### Caratteristiche Principali:
1. **Wi-Fi Hotspot Integrato Standalone**: Genera la propria rete Wi-Fi protetta `MAR-GROUND-STATION` (`192.168.42.1`). Non richiede router esterni né connessione internet per l'operatività tattica.
2. **LoRa 868 MHz come Main Link Primario**: Tutto il traffico di controllo e telemetria opera primariamente via radiofrequenza a lungo raggio LoRa.
3. **Fallback Trasparente su IP**: Se il ponte radio LoRa non è disponibile o in scenari con rete ad alta velocità disponibile, commuta in automatico su canale IP.
4. **Endpoint Compatibili per App Mobile e Dashboard**: `mar-mobile` e `mar-dashboard` si collegano nativamente all'endpoint WebSocket standard `ws://192.168.42.1:8765` e REST su porta `8000`.
5. **E-STOP Ridondante ad Altissima Priorità**: L'arresto di emergenza viene trasmesso simultaneamente su **entrambi i canali (LoRa con burst x3 e IP)** per garantire l'arresto immediato dei motori.
6. **Commander Watchdog (Dead-Man's Switch)**: Se il comandante perde il collegamento Wi-Fi mentre il cane è in moto, la Ground Station invia automaticamente un comando di arresto di sicurezza entro 1.5 secondi.

---

## Installazione Rapida su DietPi

1. Scarica l'immagine ufficiale [DietPi per Raspberry Pi](https://dietpi.com) e flashala su microSD.
2. Inserisci la microSD nel Raspberry Pi 3/4 con il Waveshare SX1262 LoRa HAT montato.
3. Clona questa repository sul Raspberry Pi:
   ```bash
   git clone https://github.com/MAR-Quadrupede/mar-ground-station.git /opt/mar-ground-station
   cd /opt/mar-ground-station
   ```
4. Esegui lo script di configurazione automatica:
   ```bash
   sudo ./scripts/setup_dietpi.sh
   ```
   Lo script configurerà l'hotspot Wi-Fi, abiliterà SPI/UART, installerà i pacchetti e avvierà il servizio `mar-ground-station.service`.

---

## Utilizzo sul Campo

1. Accendi la Ground Station (tramite alimentatore USB o qualsiasi powerbank 5V/2.5A+).
2. Sullo smartphone o laptop del Comandante, collegati alla rete Wi-Fi:
   - **SSID**: `MAR-GROUND-STATION`
   - **Chiave WPA**: `mar_field_access`
3. Avvia l'app `mar-mobile` o apri `mar-dashboard`:
   - L'endpoint principale è configurato su `ws://192.168.42.1:8765` (WebSocket) e `http://192.168.42.1:8000` (REST).
   - In `mar-mobile`, seleziona il profilo server preimpostato **Ground Station Field AP (192.168.42.1)**.

---

## Tool di Diagnostica Radio da Terminale

Per verificare il link radio direttamente da SSH sul Raspberry Pi della Ground Station:
```bash
/opt/mar-ground-station/venv/bin/python scripts/test_radio_link.py
```
Mostra RSSI, SNR, telemetria decodificata in tempo reale e permette l'invio interattivo di comandi di marcia ed E-STOP.
