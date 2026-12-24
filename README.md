# bishkek-air-quality-ai

An open, reproducible 48-hour PM2.5 forecast for Bishkek, Kyrgyzstan, with a page in
Russian, Kyrgyz and English. No API keys are needed.

**Live page: <https://ivanekeeee.github.io/bishkek-air-quality-ai/>**

People in Bishkek judge the air by whether they can see the mountains, so the page draws
the city as the forecast says it will look. Drag through 48 hours to watch the smog hide
or reveal the Ala-Too range, lift the smog to compare, and find the cleanest time to go out.

**Status: experimental, first version, no known users yet.** It does not replace
official warnings or medical advice.

[Русский](#кратко-по-русски) · [Кыргызча](#кыскача-кыргызча)

## Why

- The World Bank reports that Bishkek's average PM2.5 in 2022 was
  [nearly seven times the WHO guideline](https://www.worldbank.org/en/events/2023/12/12/report-launch-air-quality-analysis-for-bishkek).
- UNEP and UNDP estimate that air pollution caused
  [4,100 to 5,000 premature deaths a year in the Kyrgyz Republic](https://www.unep.org/news-and-stories/press-release/ditch-coal-homes-tackle-air-pollution-bishkek-un-report)
  in 2010–2019. This is a figure for the whole country.

Forecasts already exist at [aqicn](https://aqicn.org/forecast/bishkek/) and
[IQAir](https://www.iqair.com/kyrgyzstan/bishkek). This project adds open code, published
errors, and a public log of forecasts and readings so that anyone can score it.

## How well does it work?

Mean absolute error in µg/m³; lower is better. All weather inputs are forecasts issued
two days ahead, so no future information is used.

**Embassy monitor, November 2024 – February 2025** (never used in training)

| Method | Error | Unhealthy hours caught | Alerts that were right |
|---|---|---|---|
| Model with recent readings | **27.0** | 82% | 57% |
| Model with weather only | 28.0 | 84% | 54% |
| Same hour yesterday | 37.8 | 42% | 41% |
| CAMS global model | 33.0 | 0% | none issued |

**City sensor network, January – March 2026** (the method used by the live page)

| Method | Error | Unhealthy hours caught | Alerts that were right |
|---|---|---|---|
| Weather, shifted to recent readings | **54.6** | 69% | 76% |
| Weather only | 62.2 | 43% | 82% |
| Mean of the last 24 hours | 65.6 | 79% | 60% |

The live method's error is 17% below the best simple method (95% interval 8–24%).
"Unhealthy" means 55.5 µg/m³ or more.

### Known weaknesses

- **It reads too low in heavy smog**, by 25 µg/m³ on average in the 2026 test.
- The network sensors are low-cost and uncorrected, so part of that gap may be theirs.
- The live page depends on one sensor. The test used a median of several, so live
  errors may be larger. Until 12 hours of readings are stored, no shift is applied.
- We first tried a fixed embassy-to-city correction. It made the 2026 results worse
  and was dropped. The current method was therefore the second one scored on that period.
- The Kyrgyz text has not yet been checked by a native speaker. Corrections are welcome.

## A data problem others should know about

About a third of the embassy monitor's archived hourly values from March 2023 to
January 2025 are not usable measurements, and they make the air look cleaner than it
was. See [docs/DATA_QUALITY.md](docs/DATA_QUALITY.md) for the evidence and the fix.

## Run it

```bash
uv sync
uv run pytest
uv run python -m bishkek_air.evaluate   # first table, about 2 minutes
uv run python -m bishkek_air.city       # second table
uv run python -m bishkek_air.live       # writes site/forecast.json
uv run python -m http.server -d site    # open http://localhost:8000
```

The downloaded data is in `data/`. To fetch it again: `uv run python -m bishkek_air.fetch`.
Full results are in `results/`. A GitHub Actions job updates the forecast every hour
and keeps readings and forecasts in `log/`.

## Related work

- [pm25-central-asia](https://github.com/icantseesharptoo/pm25-central-asia): PM2.5 in Almaty, Bishkek and Tashkent
- [bishkek-air-quality-datasets](https://github.com/h1ut/bishkek-air-quality-datasets): dataset catalogue
- [internship26](https://github.com/sarmanovmarlen89-glitch/internship26): forecast intervals for Bishkek

## Contributing

Most useful now: a correction for low-cost sensors in winter smog, more live sensors,
and a review of the Kyrgyz text. Please open an issue first.

## Data and licence

PM2.5: US Department of State / AirNow and Clarity sensors through
[OpenAQ](https://openaq.org); live sensor from [AirGradient](https://www.airgradient.com).
Weather and CAMS: [Open-Meteo](https://open-meteo.com) and Copernicus.
Data stays under its original licences. Code: MIT. Built with help from Claude.

## Кратко по-русски

Открытый экспериментальный прогноз PM2.5 для Бишкека на 48 часов. На зиме 2026,
которую модель не видела, ошибка на 17% ниже лучшего простого способа, но сильный смог
прогноз занижает. Он не заменяет официальные предупреждения. Код, данные и ошибки открыты.

## Кыскача кыргызча

Бишкек үчүн PM2.5тин 48 сааттык ачык эксперименталдык болжолу. Катуу ышты болжол төмөн
көрсөтүшү мүмкүн. Ал расмий эскертүүлөрдү алмаштырбайт. Коду жана маалыматы ачык.
