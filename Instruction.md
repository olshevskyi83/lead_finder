# =========================
# LEAD FINDER V8 — ПОВНА ІНСТРУКЦІЯ
# Ubuntu / Linux
# =========================


# 1. СТВОРИ VENV
python3 -m venv .venv


# 2. АКТИВУЙ VENV
source .venv/bin/activate


# 3. ОНОВИ PIP
python -m pip install --upgrade pip


# 7. ВСТАНОВИ ЗАЛЕЖНОСТІ
pip install -r requirements_v3.txt


# 8. ПЕРЕВІР, ЩО ВСЕ ВСТАЛО
python -V
pip list


Приклад 1
python3 lead_research_regions_v8.py \
  --config configs/eu/germany.yaml \
  --provider ddgs \
  --output-prefix runs/germany_2026_04_20
Приклад 2
python3 lead_research_regions_v8.py \
  --config configs/buyer_types/leather_chemicals.yaml \
  --provider ddgs \
  --output-prefix runs/leather_chemicals_2026_04_20
Приклад 3 — через Serper
export SERPER_API_KEY="твій_ключ"

python3 lead_research_regions_v8.py \
  --config configs/global/japan.yaml \
  --provider serper \
  --output-prefix runs/japan_2026_04_20_serper
# =========================
# ЯК ЗРОБИТИ ОКРЕМІ ФАЙЛИ ЗАПУСКУ
# =========================

cat > run_eu.sh << 'EOF'
#!/usr/bin/env bash
cd ~/lead_finder_v3 || exit 1
source .venv/bin/activate
python lead_finder_v3.py \
  --config config_eu_v3.yaml \
  --output Master_DB_eu.xlsx \
  --log eu_log.csv
EOF
chmod +x run_eu.sh


cat > run_china.sh << 'EOF'
#!/usr/bin/env bash
cd ~/lead_finder_v3 || exit 1
source .venv/bin/activate
python lead_finder_v3.py \
  --config config_china_v3.yaml \
  --output Master_DB_china.xlsx \
  --log china_log.csv
EOF
chmod +x run_china.sh


cat > run_leather.sh << 'EOF'
#!/usr/bin/env bash
cd ~/lead_finder_v3 || exit 1
source .venv/bin/activate
python lead_finder_v3.py \
  --config config_leather_v3.yaml \
  --output Master_DB_leather.xlsx \
  --log leather_log.csv
EOF
chmod +x run_leather.sh


cat > run_shoe_care.sh << 'EOF'
#!/usr/bin/env bash
cd ~/lead_finder_v3 || exit 1
source .venv/bin/activate
python lead_finder_v3.py \
  --config config_shoe_care_v3.yaml \
  --output Master_DB_shoe_care.xlsx \
  --log shoe_care_log.csv
EOF
chmod +x run_shoe_care.sh


# =========================
# ЗАПУСК ЧЕРЕЗ ГОТОВІ SH
# =========================

./run_eu.sh
./run_china.sh
./run_leather.sh
./run_shoe_care.sh


# =========================
# ШВИДКИЙ МІНІМУМ
# =========================

mkdir -p ~/lead_finder_v3
cd ~/lead_finder_v3
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements_v3.txt

python lead_finder_v3.py \
  --config config_global_v3.yaml \
  --output Master_DB_global.xlsx \
  --log global_log.csv
