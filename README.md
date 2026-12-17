# CableGuard IoT — Underground Cable Breakdown Detection

An ESP32-based educational 5V DC cable monitoring prototype. Two voltage-divider sensors measure the sending and receiving ends. The ESP32 detects voltage loss and controls the buzzer even when Wi-Fi or the laptop is unavailable. The laptop collects live data, sends Telegram notifications, records independently labeled training sessions, trains a Random Forest, and serves a responsive web dashboard.

## 1. Hardware — unchanged

| Component | Connection |
|---|---|
| Sensor 1 signal S | GPIO34 |
| Sensor 2 signal S | GPIO35 |
| Buzzer + | GPIO26 (only if rated for 3.3V and GPIO-safe current) |
| Buzzer − | GND |
| Female DC jack + | Sensor 1 VCC screw |
| Sensor 1 VCC screw | Sensor 2 VCC screw via removable demo jumper |
| Female DC jack − | Sensor 1 and 2 GND screws and ESP32 GND |
| Sensor 1 and 2 header − | ESP32 GND |
| Sensor 1 and 2 header + | Unconnected on standard passive divider modules |
| ESP32 supply | Laptop USB, separate from 5V adapter |

Keep the hardware that you already tested. No LCD, external resistors, GPS or push buttons are used. The firmware retains both calibration factors at 1.0 because the existing readings were approximately 5.18 V at both ends. Calibrate using a multimeter if needed.

Only use an isolated 5V DC demonstration supply; never connect to mains or actual underground cables. Turn the adapter off before loosening screws; use a removable insulated jumper connector to simulate a break. Keep common GND connected and keep exposed powered wires away from GND. A bare, 5V or higher-current buzzer may need a driver; confirm the current/voltage rating before connecting directly.

## 2. Upload ESP32 firmware

1. Open `esp32/CableGuard/CableGuard.ino` in Arduino IDE.
2. Edit `WIFI_SSID` and `WIFI_PASSWORD` for the same Wi-Fi/hotspot as your laptop. Change `AP_PASSWORD` if desired.
3. Select **ESP32 Dev Module**, correct COM port and upload. No extra Arduino libraries are needed beyond the ESP32 board package (WiFi and WebServer are included).
4. Open Serial Monitor at **115200 baud**. The program reports readings and a URL such as `http://192.168.1.105/api/live`. Use the actual address displayed.
5. Open that URL in a browser on the same network. You should see JSON with `sending`, `receiving`, `status`, `candidate`, `buzzer`, and unique sample identifiers.

The ESP32 samples approximately twice per second, and confirms a changed state for at least 1 second. The 5V adapter and ESP32 USB power remain separate. Local buzzer detection does not depend on Python.

If Wi-Fi fails, the ESP32 starts the **CableGuard-ESP32** hotspot after about 15 seconds. Connect the laptop to it using **CableGuard518** (or your edited password) and set `ESP32_URL=http://192.168.4.1`. Check the actual Serial Monitor address. The fallback hotspot does not provide Internet automatically; Telegram requires an Internet route from the laptop.

## 3. Install Python (Windows PowerShell)

Recommended: Python 3.11 or 3.12, available at https://www.python.org/downloads/. During installation select **Add Python to PATH**. Unzip this archive. Open PowerShell/VS Code terminal in the extracted `CableGuard_IoT` folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If you installed Python 3.12 instead, run `py -3.12 -m venv .venv` as the first command. Using the full venv Python path avoids PowerShell activation-policy problems. Do not install packages into the global Python environment.

## 4. Configure ESP32 and Telegram

Open `.env` using VS Code or Notepad. Replace all example values:

```ini
ESP32_URL=http://192.168.1.105
TELEGRAM_BOT_TOKEN=YOUR_REAL_BOT_TOKEN
TELEGRAM_CHAT_ID=YOUR_REAL_CHAT_ID
PORT=8080
POLL_SECONDS=1
```

Use your existing Telegram bot, or open @BotFather and send /newbot. Open the new bot's chat and send /start. If necessary, obtain your chat ID using Telegram's getUpdates method after sending a message to the bot. See https://core.telegram.org/bots/api#getupdates. A bot with an existing webhook will need the corresponding setup adjusted by its owner before getUpdates works. Never publish the token or the .env file. Leave both Telegram fields blank to monitor without Telegram.

Test just Telegram first:

```powershell
.\.venv\Scripts\python.exe test_telegram.py
```

A successful response means Telegram accepted the message; verify it on your phone. If there is an error, verify Internet access, bot token, chat ID and /start. The script uses Telegram's HTTPS sendMessage API with normal certificate verification; it does not print the token. No actual credentials are included in this ZIP.

## 5. Start the complete system

```powershell
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:8080** on the laptop. Keep this terminal running. Stop with Ctrl+C.

Data flow:

ESP32 ADC GPIO34 / GPIO35 → local rule + GPIO26 buzzer → Wi-Fi JSON endpoint → Python collector → SQLite → live web dashboard + Telegram outbox + ML inference.

The dashboard displays the sending and receiving voltages, loss and drop percentage, affected endpoint and possible break diagram, confirmed alarm state, history chart, ML prediction, Telegram delivery state and session controls. CSV export contains logged samples, timestamps, sending and receiving voltages, affected wire/end, voltage loss, percentage drop, manually verified labels and session IDs. The local server listens only on loopback. Do not expose this prototype publicly or share its unauthenticated ESP32 endpoint outside a trusted LAN.

### Expected physical tests

| Test | Sensor 1 | Sensor 2 | Status / affected end | Buzzer |
|---|---:|---:|---|---|
| Adapter on; jumper connected | about 5.18V | about 5.18V | NORMAL / both present | OFF |
| Adapter on; positive jumper open | about 5.18V | about 0V | CABLE BREAKDOWN / receiving end missing voltage | ON |
| Restore jumper | about 5.18V | about 5.18V | NORMAL / recovered | OFF |
| Adapter off; ESP32 USB still connected | about 0V | about 0V | SUPPLY FAILURE / both ends missing | ON |
| Source low while receiver still powered | low | present | SENSOR CHECK / inspect wiring | ON |

These are example values. The buzzer reading represents the GPIO command, not a feedback sensor confirming sound. The two sensors cannot uniquely identify a broken cable versus a disconnected or faulty receiving sensor. No exact distance is estimated. No physical partial-drop training is claimed because there is no external load resistor.

When a confirmed state changes, Python queues an alert (including affected endpoint). Initial normal state is quiet; the initial fault, new confirmed fault types and recovery generate messages. Pending messages are persisted and retried with increasing delays; network problems do not stop the ESP32 buzzer. Alerts require the laptop app and Internet. If the laptop or Wi-Fi is offline, fault transitions during that gap cannot be reconstructed reliably; the dashboard marks stale readings. Delayed delivery may occur; duplicates are possible if delivery succeeds but acknowledgement/storage fails. No Telegram messages are generated by the ML model.

## 6. Collect genuine labeled training data

Do not fabricate CSV values or automatically call rule predictions ground truth. The included data and model folders are intentionally empty.

1. Start the dashboard and verify both voltages.
2. Set a known physical condition from the test table. Choose its label in **Collect verified training data** and click **Start recording**.
3. Wait until the counter has at least **15 labeled samples** (about 15–20 seconds). The app skips the first two seconds and voltage transition samples.
4. Click **Stop session** **before** changing the real hardware.
5. Repeat the physical test independently, restoring/changing the circuit between each new session.
6. Record at least **4 independent sessions per class**, each with at least 15 samples:
   - NORMAL (cable connected)
   - CABLE BREAKDOWN (positive cable disconnected, adapter on)
   - SUPPLY FAILURE (adapter off, ESP32 stays USB-powered)

That is a minimum of 180 independently labeled rows. More sessions under realistic repeatable conditions are recommended. Avoid artificially splitting one uninterrupted recording into several sessions. Unexpected readings should be investigated rather than relabeled from the rule. If the connection goes stale or the ESP32 restarts, start a new labeled session.

## 7. Train the model and view live predictions

Stop recording. Click **Train Random Forest** once sufficient sessions are shown for every class. Alternatively stop the dashboard and run:

```powershell
.\.venv\Scripts\python.exe train_model.py
.\.venv\Scripts\python.exe app.py
```

The model uses sending voltage, receiving voltage, their signed difference, and receiving/sending ratio when supply is present. The script retains entire recording sessions for testing, with at least one held-out session from each class. It saves the fitted model to `models/cable_model.joblib` and metrics to `models/metrics.json`. The dashboard reloads the saved model automatically. Never load a joblib file from an untrusted source.

The displayed ML vote share is a classifier score, not calibrated fault probability or prediction of future failures. The model classifies only the current measured condition; it withholds output for unsupported conditions, stale data and transitions. The hardware rule remains authoritative for buzzer/Telegram. The displayed accuracy measures held-out bench sessions, not industrial validation. Real-world deployment, GPS, Firebase and cable-distance estimation are outside this version.

## 8. Project structure

```
CableGuard_IoT/
  esp32/CableGuard/CableGuard.ino    ESP32 firmware (same pins)
  app.py                           collector, web server and Telegram worker
  core.py                          validation, CSV/SQLite support, alert transport
  train_model.py                   real-session grouped training and evaluation
  test_telegram.py                 one-message notification test
  web/                             dashboard HTML/CSS/JavaScript
  data/                            generated SQLite data
  models/                          generated model and metrics
  tests/                           offline validation tests (temporary fixtures)
  .env.example                     settings template
  .gitignore                       excludes secrets, generated DB/model and venv
  requirements.txt
  README.md
```

## 9. Troubleshooting

- **Dashboard says offline:** Confirm the IP by opening the ESP32's /api/live URL directly. Laptop and ESP32 must be on the same reachable Wi-Fi network. Some hotspots isolate clients. Update .env and restart app.py when IP changes.
- **No sensor readings after upload:** Keep prior wiring unchanged, check Serial Monitor at 115200, verify 5V adapter and common ground.
- **Buzzer doesn't sound:** Confirm the two-pin buzzer is active, 3.3V-compatible and within the board GPIO current limit. If not, use a suitable driver.
- **No Telegram alerts:** First run test_telegram.py. Ensure /start was sent, credentials match, and the laptop has Internet. Fault alerts are state changes, not repeated every reading.
- **No machine learning prediction:** Train on real labeled data first. Check all three session counts. Verify the rule state has stabilized.
- **Port busy:** Edit PORT in .env (e.g. 8081), restart, and open the new loopback URL.
- **GitHub:** keep .env and private credentials out of version control. The ignored SQLite/model files are runtime artifacts.

## 10. Offline developer tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests use only temporary fixture data and mock notification transport; they do not produce or include a trained real-world model, or send actual Telegram messages.
