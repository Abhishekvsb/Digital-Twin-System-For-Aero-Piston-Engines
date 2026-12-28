# M8 Scenario Study – Results

1,000 simulated missions at the decision point (6 h on station in a 20 h mission, 2 h from base). Hidden true engine states; the twin sees estimates with the errors measured in M4, M6 and M7; the true failure rates differ from the twin's by a factor of 0.5–2 per mission. See scenario_study.py.

Missions by true state: healthy 583, worn 97, cooling_fault 57, bearing_wear 57, spark_plug 53, oil_leak 53, turbo_degradation 52, sensor false alarm 48.

| Policy | Aircraft lost per 1,000 missions | Loiter hours delivered | Missions aborted | Aborts that were not needed |
|---|---|---|---|---|
| always continue | 46.8 | 95.3% | 0.0% | 0% |
| abort on any alert | 24.1 | 58.3% | 41.6% | 42% |
| twin decision | 6.4 | 80.8% | 18.9% | 20% |
| oracle | 4.5 | 84.5% | 15.3% | 0% |

Aircraft lost per 1,000 missions, by true engine state:

| True state | always continue | abort on any alert | twin decision | oracle |
|---|---|---|---|---|
| turbo_degradation | 95.6 | 89.9 | 7.8 | 8.0 |
| spark_plug | 37.9 | 35.3 | 23.6 | 3.4 |
| healthy | 1.2 | 1.2 | 1.2 | 1.2 |
| worn | 14.9 | 0.3 | 1.1 | 1.2 |
| oil_leak | 183.6 | 72.1 | 22.6 | 21.0 |
| cooling_fault | 410.6 | 198.1 | 30.1 | 19.6 |
| sensor false alarm | 1.2 | 0.3 | 0.7 | 1.2 |
| bearing_wear | 78.3 | 29.1 | 16.2 | 12.9 |

What the twin chose, by true state:

| True state | Twin decisions |
|---|---|
| bearing_wear | return, low power 79%, reduce power 21% |
| cooling_fault | return, low power 86%, reduce power 11%, return to base 4% |
| healthy | continue 99%, reduce power 1% |
| oil_leak | return, low power 98%, reduce power 2% |
| sensor false alarm | return, low power 52%, reduce power 48% |
| spark_plug | continue 66%, reduce power 34% |
| turbo_degradation | reduce power 98%, return, low power 2% |
| worn | continue 46%, reduce power 38%, return, low power 12%, return to base 3% |

![Scenario study](scenario_study.png)

**Sensitivity to the aircraft value** (twin decision):

| Aircraft value (loiter hours) | Lost per 1,000 | Loiter hours delivered | Aborted |
|---|---|---|---|
| 100 | 12.8 | 92.3% | 6.6% |
| 300 | 6.4 | 80.8% | 18.9% |
| 1000 | 5.5 | 76.3% | 23.5% |

**What this means**

- The twin cuts aircraft losses from 46.8 to 6.4 per 1,000 missions compared with ignoring it, while delivering 81% of the planned loiter hours (ignoring it: 95%).
- The cautious rule (abort on any alert) loses 24.1 per 1,000 and delivers 58%: it aborts 42% of missions, and 42% of those aborts were not needed. The twin can tell a spark plug fault or a mildly worn turbo (fly on, perhaps at lower power) from an oil leak (go home).
- The oracle, which knows the true state, loses 4.5 per 1,000: the gap to the twin is the price of estimation errors and wrong rate assumptions.
- A higher aircraft value makes the twin more cautious, as it should.
- Where the twin is weakest: (1) spark plug faults. The lower combustion efficiency leaves the engine just short of 75 % power at 4,500 m for the transit home, and whether it is short lies within the health estimate's error (±0.03), so the twin sometimes continues when it should reduce power. (2) Sensor false alarms: the twin believes the misclassified fault and returns in about half of them. Checking sensors before the classifier (a known follow-up from M5/M6) would remove most of these.

**Limitations**

- The truth is simulated with the same kind of reliability model as the twin's (with different rates); a real fleet would include failure modes neither model knows.
- The fleet is enriched with problems (40 % of missions have a fault, a worn engine or a false alarm, far more than a real fleet), so the absolute loss numbers are high; the comparison between policies is the result.
- One decision point per mission; in flight the twin would decide again every minute as estimates change.
- The shares of faults and the estimate errors are assumptions taken from the earlier modules' results on simulated data.
