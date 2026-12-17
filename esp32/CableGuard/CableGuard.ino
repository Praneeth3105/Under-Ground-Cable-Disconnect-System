#include <WiFi.h>
#include <WebServer.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <esp_system.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <atomic>
#include <time.h>
#include <math.h>

// Tested wiring — no pin changes, no LCD or push buttons.
constexpr int SENSOR_1 = 34;
constexpr int SENSOR_2 = 35;
constexpr int BUZZER = 26;
constexpr float DIVIDER_RATIO = 5.0f;
constexpr float CALIBRATION_1 = 1.0f;
constexpr float CALIBRATION_2 = 1.0f;
constexpr unsigned long SAMPLE_MS = 500;
constexpr unsigned long CONFIRM_MS = 1000;
constexpr unsigned long UPLOAD_MS = 2000;

// Enter your Wi-Fi and Firebase settings. Do not commit this file with secrets.
const char* WIFI_SSID = "OnePlus Nord CE 2 Lite 5G";
const char* WIFI_PASSWORD = "AKTM@2231";
const char* AP_SSID = "CableGuard-ESP32";
const char* AP_PASSWORD = "CableGuard518";
const char* FIREBASE_URL = "https://cable-f0899-default-rtdb.firebaseio.com";
const char* FIREBASE_API_KEY = "AIzaSyBakYVfg-dSgLK5PfUylp7HtiC8Y_0eZyg";
const char* FIREBASE_EMAIL = "muvvalapraneeth@gmail.com";
const char* FIREBASE_PASSWORD = "AKTM@2231";

// Public trust anchors from the system CA store. Verified TLS only.
static const char FIREBASE_ROOTS[] PROGMEM = R"PEM(
-----BEGIN CERTIFICATE-----
MIIFVzCCAz+gAwIBAgINAgPlk28xsBNJiGuiFzANBgkqhkiG9w0BAQwFADBHMQsw
CQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2VzIExMQzEU
MBIGA1UEAxMLR1RTIFJvb3QgUjEwHhcNMTYwNjIyMDAwMDAwWhcNMzYwNjIyMDAw
MDAwWjBHMQswCQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZp
Y2VzIExMQzEUMBIGA1UEAxMLR1RTIFJvb3QgUjEwggIiMA0GCSqGSIb3DQEBAQUA
A4ICDwAwggIKAoICAQC2EQKLHuOhd5s73L+UPreVp0A8of2C+X0yBoJx9vaMf/vo
27xqLpeXo4xL+Sv2sfnOhB2x+cWX3u+58qPpvBKJXqeqUqv4IyfLpLGcY9vXmX7w
Cl7raKb0xlpHDU0QM+NOsROjyBhsS+z8CZDfnWQpJSMHobTSPS5g4M/SCYe7zUjw
TcLCeoiKu7rPWRnWr4+wB7CeMfGCwcDfLqZtbBkOtdh+JhpFAz2weaSUKK0Pfybl
qAj+lug8aJRT7oM6iCsVlgmy4HqMLnXWnOunVmSPlk9orj2XwoSPwLxAwAtcvfaH
szVsrBhQf4TgTM2S0yDpM7xSma8ytSmzJSq0SPly4cpk9+aCEI3oncKKiPo4Zor8
Y/kB+Xj9e1x3+naH+uzfsQ55lVe0vSbv1gHR6xYKu44LtcXFilWr06zqkUspzBmk
MiVOKvFlRNACzqrOSbTqn3yDsEB750Orp2yjj32JgfpMpf/VjsPOS+C12LOORc92
wO1AK/1TD7Cn1TsNsYqiA94xrcx36m97PtbfkSIS5r762DL8EGMUUXLeXdYWk70p
aDPvOmbsB4om3xPXV2V4J95eSRQAogB/mqghtqmxlbCluQ0WEdrHbEg8QOB+DVrN
VjzRlwW5y0vtOUucxD/SVRNuJLDWcfr0wbrM7Rv1/oFB2ACYPTrIrnqYNxgFlQID
AQABo0IwQDAOBgNVHQ8BAf8EBAMCAYYwDwYDVR0TAQH/BAUwAwEB/zAdBgNVHQ4E
FgQU5K8rJnEaK0gnhS9SZizv8IkTcT4wDQYJKoZIhvcNAQEMBQADggIBAJ+qQibb
C5u+/x6Wki4+omVKapi6Ist9wTrYggoGxval3sBOh2Z5ofmmWJyq+bXmYOfg6LEe
QkEzCzc9zolwFcq1JKjPa7XSQCGYzyI0zzvFIoTgxQ6KfF2I5DUkzps+GlQebtuy
h6f88/qBVRRiClmpIgUxPoLW7ttXNLwzldMXG+gnoot7TiYaelpkttGsN/H9oPM4
7HLwEXWdyzRSjeZ2axfG34arJ45JK3VmgRAhpuo+9K4l/3wV3s6MJT/KYnAK9y8J
ZgfIPxz88NtFMN9iiMG1D53Dn0reWVlHxYciNuaCp+0KueIHoI17eko8cdLiA6Ef
MgfdG+RCzgwARWGAtQsgWSl4vflVy2PFPEz0tv/bal8xa5meLMFrUKTX5hgUvYU/
Z6tGn6D/Qqc6f1zLXbBwHSs09dR2CQzreExZBfMzQsNhFRAbd03OIozUhfJFfbdT
6u9AWpQKXCBfTkBdYiJ23//OYb2MI3jSNwLgjt7RETeJ9r/tSQdirpLsQBqvFAnZ
0E6yove+7u7Y/9waLd64NnHi/Hm3lCXRSHNboTXns5lndcEZOitHTtNCjv0xyBZm
2tIMPNuzjsmhDYAPexZ3FL//2wmUspO8IFgV6dtxQ/PeEMMA3KgqlbbC1j+Qa3bb
bP6MvPJwNQzcmRk13NfIRmPVNnGuV/u3gm3c
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIFVzCCAz+gAwIBAgINAgPlrsWNBCUaqxElqjANBgkqhkiG9w0BAQwFADBHMQsw
CQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2VzIExMQzEU
MBIGA1UEAxMLR1RTIFJvb3QgUjIwHhcNMTYwNjIyMDAwMDAwWhcNMzYwNjIyMDAw
MDAwWjBHMQswCQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZp
Y2VzIExMQzEUMBIGA1UEAxMLR1RTIFJvb3QgUjIwggIiMA0GCSqGSIb3DQEBAQUA
A4ICDwAwggIKAoICAQDO3v2m++zsFDQ8BwZabFn3GTXd98GdVarTzTukk3LvCvpt
nfbwhYBboUhSnznFt+4orO/LdmgUud+tAWyZH8QiHZ/+cnfgLFuv5AS/T3KgGjSY
6Dlo7JUle3ah5mm5hRm9iYz+re026nO8/4Piy33B0s5Ks40FnotJk9/BW9BuXvAu
MC6C/Pq8tBcKSOWIm8Wba96wyrQD8Nr0kLhlZPdcTK3ofmZemde4wj7I0BOdre7k
RXuJVfeKH2JShBKzwkCX44ofR5GmdFrS+LFjKBC4swm4VndAoiaYecb+3yXuPuWg
f9RhD1FLPD+M2uFwdNjCaKH5wQzpoeJ/u1U8dgbuak7MkogwTZq9TwtImoS1mKPV
+3PBV2HdKFZ1E66HjucMUQkQdYhMvI35ezzUIkgfKtzra7tEscszcTJGr61K8Yzo
dDqs5xoic4DSMPclQsciOzsSrZYuxsN2B6ogtzVJV+mSSeh2FnIxZyuWfoqjx5RW
Ir9qS34BIbIjMt/kmkRtWVtd9QCgHJvGeJeNkP+byKq0rxFROV7Z+2et1VsRnTKa
G73VululycslaVNVJ1zgyjbLiGH7HrfQy+4W+9OmTN6SpdTi3/UGVN4unUu0kzCq
gc7dGtxRcw1PcOnlthYhGXmy5okLdWTK1au8CcEYof/UVKGFPP0UJAOyh9OktwID
AQABo0IwQDAOBgNVHQ8BAf8EBAMCAYYwDwYDVR0TAQH/BAUwAwEB/zAdBgNVHQ4E
FgQUu//KjiOfT5nK2+JopqUVJxce2Q4wDQYJKoZIhvcNAQEMBQADggIBAB/Kzt3H
vqGf2SdMC9wXmBFqiN495nFWcrKeGk6c1SuYJF2ba3uwM4IJvd8lRuqYnrYb/oM8
0mJhwQTtzuDFycgTE1XnqGOtjHsB/ncw4c5omwX4Eu55MaBBRTUoCnGkJE+M3DyC
B19m3H0Q/gxhswWV7uGugQ+o+MePTagjAiZrHYNSVc61LwDKgEDg4XSsYPWHgJ2u
NmSRXbBoGOqKYcl3qJfEycel/FVL8/B/uWU9J2jQzGv6U53hkRrJXRqWbTKH7QMg
yALOWr7Z6v2yTcQvG99fevX4i8buMTolUVVnjWQye+mew4K6Ki3pHrTgSAai/Gev
HyICc/sgCq+dVEuhzf9gR7A/Xe8bVr2XIZYtCtFenTgCR2y59PYjJbigapordwj6
xLEokCZYCDzifqrXPW+6MYgKBesntaFJ7qBFVHvmJ2WZICGoo7z7GJa7Um8M7YNR
TOlZ4iBgxcJlkoKM8xAfDoqXvneCbT+PHV28SSe9zE8P4c52hgQjxcCMElv924Sg
JPFI/2R80L5cFtHvma3AH/vLrrw4IgYmZNralw4/KBVEqE8AyvCazM90arQ+POuV
7LXTWtiBmelDGDfrs7vRWGJB82bSj6p4lVQgw1oudCvV0b4YacCs1aTPObpRhANl
6WLAYv7YTVWW4tAR+kg0Eeye7QUd5MjWHYbL
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICCTCCAY6gAwIBAgINAgPluILrIPglJ209ZjAKBggqhkjOPQQDAzBHMQswCQYD
VQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2VzIExMQzEUMBIG
A1UEAxMLR1RTIFJvb3QgUjMwHhcNMTYwNjIyMDAwMDAwWhcNMzYwNjIyMDAwMDAw
WjBHMQswCQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2Vz
IExMQzEUMBIGA1UEAxMLR1RTIFJvb3QgUjMwdjAQBgcqhkjOPQIBBgUrgQQAIgNi
AAQfTzOHMymKoYTey8chWEGJ6ladK0uFxh1MJ7x/JlFyb+Kf1qPKzEUURout736G
jOyxfi//qXGdGIRFBEFVbivqJn+7kAHjSxm65FSWRQmx1WyRRK2EE46ajA2ADDL2
4CejQjBAMA4GA1UdDwEB/wQEAwIBhjAPBgNVHRMBAf8EBTADAQH/MB0GA1UdDgQW
BBTB8Sa6oC2uhYHP0/EqEr24Cmf9vDAKBggqhkjOPQQDAwNpADBmAjEA9uEglRR7
VKOQFhG/hMjqb2sXnh5GmCCbn9MN2azTL818+FsuVbu/3ZL3pAzcMeGiAjEA/Jdm
ZuVDFhOD3cffL74UOO0BzrEXGhF16b0DjyZ+hOXJYKaV11RZt+cRLInUue4X
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICCTCCAY6gAwIBAgINAgPlwGjvYxqccpBQUjAKBggqhkjOPQQDAzBHMQswCQYD
VQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2VzIExMQzEUMBIG
A1UEAxMLR1RTIFJvb3QgUjQwHhcNMTYwNjIyMDAwMDAwWhcNMzYwNjIyMDAwMDAw
WjBHMQswCQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2Vz
IExMQzEUMBIGA1UEAxMLR1RTIFJvb3QgUjQwdjAQBgcqhkjOPQIBBgUrgQQAIgNi
AATzdHOnaItgrkO4NcWBMHtLSZ37wWHO5t5GvWvVYRg1rkDdc/eJkTBa6zzuhXyi
QHY7qca4R9gq55KRanPpsXI5nymfopjTX15YhmUPoYRlBtHci8nHc8iMai/lxKvR
HYqjQjBAMA4GA1UdDwEB/wQEAwIBhjAPBgNVHRMBAf8EBTADAQH/MB0GA1UdDgQW
BBSATNbrdP9JNqPV2Py1PsVq8JQdjDAKBggqhkjOPQQDAwNpADBmAjEA6ED/g94D
9J+uHXqnLrmvT/aDHQ4thQEd0dlq7A/Cr8deVl5c1RxYIigL9zC2L7F8AjEA8GE8
p/SgguMh1YQdc4acLa/KNJvxn7kjNuK8YAOdgLOaVsjh4rsUecrNIdSUtUlD
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIDdTCCAl2gAwIBAgILBAAAAAABFUtaw5QwDQYJKoZIhvcNAQEFBQAwVzELMAkG
A1UEBhMCQkUxGTAXBgNVBAoTEEdsb2JhbFNpZ24gbnYtc2ExEDAOBgNVBAsTB1Jv
b3QgQ0ExGzAZBgNVBAMTEkdsb2JhbFNpZ24gUm9vdCBDQTAeFw05ODA5MDExMjAw
MDBaFw0yODAxMjgxMjAwMDBaMFcxCzAJBgNVBAYTAkJFMRkwFwYDVQQKExBHbG9i
YWxTaWduIG52LXNhMRAwDgYDVQQLEwdSb290IENBMRswGQYDVQQDExJHbG9iYWxT
aWduIFJvb3QgQ0EwggEiMA0GCSqGSIb3DQEBAQUAA4IBDwAwggEKAoIBAQDaDuaZ
jc6j40+Kfvvxi4Mla+pIH/EqsLmVEQS98GPR4mdmzxzdzxtIK+6NiY6arymAZavp
xy0Sy6scTHAHoT0KMM0VjU/43dSMUBUc71DuxC73/OlS8pF94G3VNTCOXkNz8kHp
1Wrjsok6Vjk4bwY8iGlbKk3Fp1S4bInMm/k8yuX9ifUSPJJ4ltbcdG6TRGHRjcdG
snUOhugZitVtbNV4FpWi6cgKOOvyJBNPc1STE4U6G7weNLWLBYy5d4ux2x8gkasJ
U26Qzns3dLlwR5EiUWMWea6xrkEmCMgZK9FGqkjWZCrXgzT/LCrBbBlDSgeF59N8
9iFo7+ryUp9/k5DPAgMBAAGjQjBAMA4GA1UdDwEB/wQEAwIBBjAPBgNVHRMBAf8E
BTADAQH/MB0GA1UdDgQWBBRge2YaRQ2XyolQL30EzTSo//z9SzANBgkqhkiG9w0B
AQUFAAOCAQEA1nPnfE920I2/7LqivjTFKDK1fPxsnCwrvQmeU79rXqoRSLblCKOz
yj1hTdNGCbM+w6DjY1Ub8rrvrTnhQ7k4o+YviiY776BQVvnGCv04zcQLcFGUl5gE
38NflNUVyRRBnMRddWQVDf9VMOyGj/8N7yy5Y0b2qvzfvGn9LhJIZJrglfCm7ymP
AbEVtQwdpf5pLGkkeB6zpxxxYu7KyJesF12KwvhHhm4qxFYxldBniYUr+WymXUad
DKqC5JlR3XC321Y9YeRq4VzW9v493kHMB65jUr9TU/Qr6cf9tveCX4XSQRjbgbME
HMUfpIBvFSDJ3gyICh3WZlXi/EjJKSZp4A==
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIB3DCCAYOgAwIBAgINAgPlfvU/k/2lCSGypjAKBggqhkjOPQQDAjBQMSQwIgYD
VQQLExtHbG9iYWxTaWduIEVDQyBSb290IENBIC0gUjQxEzARBgNVBAoTCkdsb2Jh
bFNpZ24xEzARBgNVBAMTCkdsb2JhbFNpZ24wHhcNMTIxMTEzMDAwMDAwWhcNMzgw
MTE5MDMxNDA3WjBQMSQwIgYDVQQLExtHbG9iYWxTaWduIEVDQyBSb290IENBIC0g
UjQxEzARBgNVBAoTCkdsb2JhbFNpZ24xEzARBgNVBAMTCkdsb2JhbFNpZ24wWTAT
BgcqhkjOPQIBBggqhkjOPQMBBwNCAAS4xnnTj2wlDp8uORkcA6SumuU5BwkWymOx
uYb4ilfBV85C+nOh92VC/x7BALJucw7/xyHlGKSq2XE/qNS5zowdo0IwQDAOBgNV
HQ8BAf8EBAMCAYYwDwYDVR0TAQH/BAUwAwEB/zAdBgNVHQ4EFgQUVLB7rUW44kB/
+wpu+74zyTyjhNUwCgYIKoZIzj0EAwIDRwAwRAIgIk90crlgr/HmnKAWBVBfw147
bmF0774BxL4YSFlhgjICICadVGNA3jdgUM/I2O2dgq43mLyjj0xMqTQrbO/7lZsm
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIDXzCCAkegAwIBAgILBAAAAAABIVhTCKIwDQYJKoZIhvcNAQELBQAwTDEgMB4G
A1UECxMXR2xvYmFsU2lnbiBSb290IENBIC0gUjMxEzARBgNVBAoTCkdsb2JhbFNp
Z24xEzARBgNVBAMTCkdsb2JhbFNpZ24wHhcNMDkwMzE4MTAwMDAwWhcNMjkwMzE4
MTAwMDAwWjBMMSAwHgYDVQQLExdHbG9iYWxTaWduIFJvb3QgQ0EgLSBSMzETMBEG
A1UEChMKR2xvYmFsU2lnbjETMBEGA1UEAxMKR2xvYmFsU2lnbjCCASIwDQYJKoZI
hvcNAQEBBQADggEPADCCAQoCggEBAMwldpB5BngiFvXAg7aEyiie/QV2EcWtiHL8
RgJDx7KKnQRfJMsuS+FggkbhUqsMgUdwbN1k0ev1LKMPgj0MK66X17YUhhB5uzsT
gHeMCOFJ0mpiLx9e+pZo34knlTifBtc+ycsmWQ1z3rDI6SYOgxXG71uL0gRgykmm
KPZpO/bLyCiR5Z2KYVc3rHQU3HTgOu5yLy6c+9C7v/U9AOEGM+iCK65TpjoWc4zd
QQ4gOsC0p6Hpsk+QLjJg6VfLuQSSaGjlOCZgdbKfd/+RFO+uIEn8rUAVSNECMWEZ
XriX7613t2Saer9fwRPvm2L7DWzgVGkWqQPabumDk3F2xmmFghcCAwEAAaNCMEAw
DgYDVR0PAQH/BAQDAgEGMA8GA1UdEwEB/wQFMAMBAf8wHQYDVR0OBBYEFI/wS3+o
LkUkrk1Q+mOai97i3Ru8MA0GCSqGSIb3DQEBCwUAA4IBAQBLQNvAUKr+yAzv95ZU
RUm7lgAJQayzE4aGKAczymvmdLm6AC2upArT9fHxD4q/c2dKg8dEe3jgr25sbwMp
jjM5RcOO5LlXbKr8EpbsU8Yt5CRsuZRj+9xTaGdWPoO4zzUhw8lo/s7awlOqzJCK
6fBdRoyV3XpYKBovHd7NADdBj+1EbddTKJd+82cEHhXXipa0095MJ6RMG3NzdvQX
mcIfeg7jLQitChws/zyrVQ4PkX4268NXSb7hLi18YIvDQVETI53O9zJrlAGomecs
Mx86OyXShkDOOyyGeMlhLxS67ttVb9+E7gUJTb0o2HLO02JQZR7rkpeDMdmztcpH
WD9f
-----END CERTIFICATE-----
)PEM";

WebServer server(80);
float v1 = 0, v2 = 0;
String status = "INITIALIZING", candidate = "";
bool buzzerActive = false;
uint32_t bootId, sampleId = 0;
unsigned long lastSample = 0, candidateSince = 0, sampleUptime = 0;
unsigned long wifiStart = 0, lastReconnect = 0;
bool apStarted = false, started = false, wasConnected = false;

struct Reading {
  uint32_t boot, sequence, uptime;
  float sending, receiving;
  char statusText[32], candidateText[32];
  bool buzzer;
};
QueueHandle_t firebaseQueue = nullptr;
std::atomic<int> firebaseCode{0};  // Exposed via local API, not Serial.
std::atomic<bool> firebaseOnline{false};

float readVoltage(int pin, float calibration) {
  uint32_t total = 0;
  for (int i = 0; i < 32; i++) {
    total += analogReadMilliVolts(pin);
    delay(2);
  }
  float voltage = (total / 32.0f / 1000.0f) * DIVIDER_RATIO * calibration;
  return voltage < 0.10f ? 0.0f : voltage;
}

String classify(float sending, float receiving) {
  if (sending < 1.0f) return receiving >= 1.0f ? "SENSOR CHECK" : "SUPPLY FAILURE";
  float ratio = receiving / sending;
  if (ratio < 0.10f) return "CABLE BREAKDOWN";
  if (ratio < 0.50f) return "SEVERE VOLTAGE DROP";
  if (ratio < 0.85f) return "VOLTAGE DROP";
  if (ratio > 1.15f) return "SENSOR CHECK";
  return "NORMAL";
}

const char* affectedEnd(float sending, float receiving) {
  if (sending < 1.0f) return receiving < 1.0f
    ? "BOTH ENDS / ADAPTER SUPPLY" : "SENSOR 1 / SENDING END (GPIO34)";
  float ratio = receiving / sending;
  if (ratio < 0.10f) return "SENSOR 2 / RECEIVING END (GPIO35) - POSSIBLE OPEN CABLE";
  if (ratio < 0.85f) return "SENSOR 2 / RECEIVING END (GPIO35) - LOW VOLTAGE";
  if (ratio > 1.15f) return "SENSOR 1 / SENSOR 2 - INCONSISTENT VOLTAGE";
  return "NONE - VOLTAGE PRESENT AT BOTH ENDS";
}

Reading snapshotReading() {
  Reading r{};
  r.boot = bootId; r.sequence = sampleId; r.uptime = sampleUptime;
  r.sending = v1; r.receiving = v2; r.buzzer = buzzerActive;
  status.toCharArray(r.statusText, sizeof(r.statusText));
  candidate.toCharArray(r.candidateText, sizeof(r.candidateText));
  return r;
}

void sample() {
  v1 = readVoltage(SENSOR_1, CALIBRATION_1);
  v2 = readVoltage(SENSOR_2, CALIBRATION_2);
  sampleUptime = millis();
  sampleId++;
  String next = classify(v1, v2);
  if (next != candidate) { candidate = next; candidateSince = sampleUptime; }
  if (sampleUptime - candidateSince >= CONFIRM_MS) status = candidate;
  buzzerActive = status != "NORMAL" && status != "INITIALIZING";
  digitalWrite(BUZZER, buzzerActive ? HIGH : LOW);
  if (firebaseQueue != nullptr) {
    Reading r = snapshotReading();
    xQueueOverwrite(firebaseQueue, &r);  // Latest sample, never block the alarm.
  }
}

void fillReading(JsonObject obj, const Reading& r, bool cloud) {
  obj["boot_id"] = String(r.boot, HEX);
  obj["sample_id"] = r.sequence;
  obj["uptime_ms"] = r.uptime;
  obj["sending"] = r.sending;
  obj["receiving"] = r.receiving;
  obj["status"] = r.statusText;
  obj["candidate"] = r.candidateText;
  obj["buzzer"] = r.buzzer;
  obj["affected_end"] = affectedEnd(r.sending, r.receiving);
  float loss = fmaxf(0.0f, r.sending - r.receiving);
  obj["voltage_loss"] = loss;
  if (r.sending >= 1.0f) obj["drop_percent"] = loss / r.sending * 100.0f;
  else obj["drop_percent"] = nullptr;
  if (cloud) obj["timestamp_ms"][".sv"] = "timestamp";
}

void sendLive() {
  if (!started) {
    server.send(503, "application/json", "{\"error\":\"Waiting for readings\"}");
    return;
  }
  JsonDocument doc;
  Reading r = snapshotReading();
  fillReading(doc.to<JsonObject>(), r, false);
  doc["firebase_online"] = firebaseOnline.load();
  doc["firebase_http_code"] = firebaseCode.load();
  String body; serializeJson(doc, body);
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "application/json", body);
}

bool validFirebaseUrl(String url) {
  if (!url.startsWith("https://")) return false;
  url.remove(0, 8);
  return url.indexOf('/') < 0 && url.indexOf('@') < 0 &&
         url.indexOf('?') < 0 && url.indexOf('#') < 0 &&
         (url.endsWith(".firebaseio.com") || url.endsWith(".firebasedatabase.app"));
}

int httpsRequest(const String& url, const char* method, const String& payload, String* response) {
  WiFiClientSecure tls;
  tls.setCACert(FIREBASE_ROOTS);
  tls.setHandshakeTimeout(8);
  HTTPClient http;
  http.setConnectTimeout(5000);
  http.setTimeout(6000);
  if (!http.begin(tls, url)) return -1;
  http.addHeader("Content-Type", "application/json");
  int code = http.sendRequest(method, payload);
  if (response && code > 0) *response = http.getString();
  http.end();
  return code;
}

bool firebaseLogin(String& token, String& uid, unsigned long& authenticatedAt) {
  JsonDocument doc;
  doc["email"] = FIREBASE_EMAIL;
  doc["password"] = FIREBASE_PASSWORD;
  doc["returnSecureToken"] = true;
  String payload, response;
  serializeJson(doc, payload);
  String url = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=";
  url += FIREBASE_API_KEY;
  int code = httpsRequest(url, "POST", payload, &response);
  firebaseCode.store(code);
  if (code != 200) return false;
  JsonDocument reply;
  if (deserializeJson(reply, response)) return false;
  const char* t = reply["idToken"] | "";
  const char* u = reply["localId"] | "";
  if (!*t || !*u) return false;
  token = t; uid = u;
  authenticatedAt = millis();
  return true;
}

// Dedicated worker: Wi-Fi/HTTPS latency never delays voltage/buzzer detection.
void firebaseTask(void*) {
  String root = FIREBASE_URL;
  while (root.endsWith("/")) root.remove(root.length()-1);
  String token, uid;
  unsigned long authenticatedAt = 0, lastUpload = 0, lastAuthAttempt = 0;
  bool authAttempted = false, uploaded = false;
  uint32_t lastBoot = 0, lastSequence = 0;
  bool ntpStarted = false;
  for (;;) {
    if (!validFirebaseUrl(root) || WiFi.status() != WL_CONNECTED) {
      firebaseOnline.store(false);
      firebaseCode.store(0);
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }
    if (!ntpStarted) {
      configTime(0, 0, "pool.ntp.org", "time.google.com");
      ntpStarted = true;
    }
    if (time(nullptr) < 1700000000) {
      firebaseOnline.store(false);
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }
    unsigned long now = millis();
    if (token.isEmpty() || now - authenticatedAt >= 45UL*60UL*1000UL) {
      if (authAttempted && now - lastAuthAttempt < 15000UL) {
        vTaskDelay(pdMS_TO_TICKS(500));
        continue;
      }
      authAttempted = true; lastAuthAttempt = now;
      if (!firebaseLogin(token, uid, authenticatedAt)) {
        token = ""; firebaseOnline.store(false);
        vTaskDelay(pdMS_TO_TICKS(500)); continue;
      }
    }
    Reading r{};
    if (now - lastUpload >= UPLOAD_MS &&
        xQueuePeek(firebaseQueue, &r, 0) == pdTRUE &&
        (!uploaded || r.boot != lastBoot || r.sequence != lastSequence)) {
      lastUpload = now;
      JsonDocument patch;
      fillReading(patch["current"].to<JsonObject>(), r, true);
      String key = String("history/") + String(r.boot, HEX) + "_" + String(r.sequence);
      fillReading(patch[key].to<JsonObject>(), r, true);
      String body; serializeJson(patch, body);
      String url = root + "/cableguard/" + uid + ".json?auth=" + token + "&print=silent";
      int code = httpsRequest(url, "PATCH", body, nullptr);
      firebaseCode.store(code);
      bool ok = code == 200 || code == 204;
      firebaseOnline.store(ok);
      if (ok) { uploaded = true; lastBoot = r.boot; lastSequence = r.sequence; }
      else if (code == 401) { token = ""; }
      if (!ok) vTaskDelay(pdMS_TO_TICKS(1500));
    }
    vTaskDelay(pdMS_TO_TICKS(100));
  }
}

void setup() {
  Serial.begin(115200);
  digitalWrite(BUZZER, LOW);
  pinMode(BUZZER, OUTPUT);
  pinMode(SENSOR_1, INPUT);
  pinMode(SENSOR_2, INPUT);
  analogReadResolution(12);
  analogSetPinAttenuation(SENSOR_1, ADC_11db);
  analogSetPinAttenuation(SENSOR_2, ADC_11db);
  bootId = esp_random();
  firebaseQueue = xQueueCreate(1, sizeof(Reading));
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  wifiStart = millis();
  server.on("/api/live", HTTP_GET, sendLive);
  server.on("/", HTTP_GET, []() {
    server.send(200, "text/plain", "CableGuard ESP32. Readings: /api/live");
  });
  server.begin();
  sample();
  started = true;
  lastSample = millis();
  if (firebaseQueue != nullptr) {
    BaseType_t created = xTaskCreate(firebaseTask, "Firebase", 16384, nullptr, 1, nullptr);
    if (created != pdPASS) firebaseCode.store(-100);
  }
}

void loop() {
  server.handleClient();
  unsigned long now = millis();
  if (now - lastSample >= SAMPLE_MS) { lastSample = now; sample(); }
  bool connected = WiFi.status() == WL_CONNECTED;
  // Only IP addresses are explicitly printed to the Serial Monitor.
  if (connected && !wasConnected) {
    Serial.print("ESP32 IP: ");
    Serial.println(WiFi.localIP());
  }
  if (!connected && !apStarted && now - wifiStart >= 15000) {
    WiFi.mode(WIFI_AP_STA);
    apStarted = WiFi.softAP(AP_SSID, AP_PASSWORD);
    if (apStarted) {
      Serial.print("ESP32 IP: ");
      Serial.println(WiFi.softAPIP());
    }
  }
  if (!connected && now - lastReconnect >= 30000) {
    lastReconnect = now; WiFi.reconnect();
  }
  wasConnected = connected;
  delay(2);
}
