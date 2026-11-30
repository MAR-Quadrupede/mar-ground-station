# M.A.R. — Guida Configurazione Hardware Ground Station (Waveshare SX1262 LoRa HAT)

Questa guida illustra la configurazione fisica, i ponticelli e la piedinatura del **Waveshare SX1262 LoRa HAT (868 MHz)** montato su Raspberry Pi 3 Modello B+ o Raspberry Pi 4 con sistema operativo **DietPi**.

---

## 1. Schema di Connessione e Ponticelli (Jumpers)

Il Waveshare SX1262 LoRa HAT dispone di jumper di selezione per scegliere la modalità di comunicazione tra Raspberry Pi e il chip LoRa:

### Modalità Consigliata: UART Trasparente / Seriale Diretto
Questa modalità è plug-and-play e utilizza la porta seriale hardware del Raspberry Pi:
- **Jumper A**: `TXD` connesso a `CP2102_RX` o `RPi_RX` (GPIO 15 / Pin 10)
- **Jumper B**: `RXD` connesso a `CP2102_TX` o `RPi_TX` (GPIO 14 / Pin 8)
- Dispositivo seriale su DietPi: `/dev/ttyS0` (RPi 3) oppure `/dev/ttyAMA0` (RPi 4).

### Modalità Avanzata: SPI Diretto Nativo
Per il controllo totale a basso livello del chip SX1262:
| Segnale SX1262 | Pin Raspberry Pi (BCM) | Pin Fisico Header (40-Pin) | Descrizione |
|---|---|---|---|
| **MOSI** | GPIO 10 | Pin 19 | SPI0 Master Out Slave In |
| **MISO** | GPIO 9 | Pin 21 | SPI0 Master In Slave Out |
| **SCLK** | GPIO 11 | Pin 23 | SPI0 Clock |
| **CS / NSS** | GPIO 21 (o GPIO 8) | Pin 40 (o Pin 24) | Chip Select (Attivo Basso) |
| **RESET** | GPIO 18 (o GPIO 25) | Pin 12 (o Pin 22) | Hardware Reset |
| **BUSY** | GPIO 24 | Pin 18 | Indicatore Stato Busy SX1262 |
| **DIO1** | GPIO 23 | Pin 16 | Interrupt TxDone / RxDone |
| **3.3V** | 3V3 | Pin 1 | Alimentazione logica |
| **GND** | GND | Pin 6 | Massa di riferimento |

---

## 2. Antenna e Radiofrequenza (868 MHz)

> [!CAUTION]
> **Non alimentare MAI il modulo LoRa senza antenna collegata!**
> L'emissione RF senza carico d'antenna può danneggiare in modo permanente lo stadio amplificatore di potenza (PA) del chip SX1262.

- **Connettore**: SMA femmina su HAT.
- **Antenna**: Antenna omnidirezionale a stilo a 868 MHz (guadagno tipico 2 dBi - 5 dBi).
- **Posizionamento**: Mantenere l'antenna in posizione verticale, sollevata rispetto al suolo e lontana da elementi metallici schermanti.

---

## 3. Alimentazione da Campo

Il Raspberry Pi della Ground Station può essere alimentato in due modalità:
1. **Alimentatore USB-C / Micro-USB da Rete**: 5V/3A (se presente alimentazione 220V/generatore da campo).
2. **Powerbank Commerciale USB**: 
   - Qualsiasi powerbank capace di erogare 5V @ 2.4A o 3.0A.
   - Con DietPi (consumo tipico a riposo: ~250-400 mA per RPi 3, ~500-700 mA per RPi 4), un comune powerbank da 10.000 mAh garantisce un'autonomia operativa da campo compresa tra **12 e 20 ore continue**!
