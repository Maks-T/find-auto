import streamlit as st
from curl_cffi import requests
from bs4 import BeautifulSoup
import json
import datetime
import time

# --- НАСТРОЙКИ СТРАНИЦЫ ---
st.set_page_config(page_title="Авто-Парсер av.by", page_icon="🚗", layout="wide")

# --- ЛОГИКА ПАРСИНГА И ОЦЕНКИ (Из нашего main.py) ---
def parse_cars(base_url, max_pages):
    cars = []
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://av.by/"
    }
    
    progress_bar = st.progress(0)
    status_text = st.empty()
    
    for page in range(1, max_pages + 1):
        url = f"{base_url}&page={page}"
        status_text.text(f"Скачиваю страницу {page} из {max_pages}...")
        
        success = False
        for attempt in range(3):
            try:
                response = requests.get(url, impersonate="chrome120", headers=headers, timeout=20)
                if response.status_code == 200:
                    success = True
                    break
            except Exception:
                time.sleep(2)
                
        if not success: continue

        soup = BeautifulSoup(response.text, 'html.parser')
        script_tag = soup.find('script', id='__NEXT_DATA__')
        if not script_tag: break
            
        json_data = json.loads(script_tag.string)
        adverts = json_data.get('props', {}).get('initialState', {}).get('filter', {}).get('main', {}).get('adverts', [])
        
        if not adverts: break
            
        for adv in adverts:
            try:
                link = adv.get('publicUrl', '')
                price_usd = adv.get('price', {}).get('usd', {}).get('amount', 0)
                props = {p.get('name'): p.get('value') for p in adv.get('properties', [])}
                title = f"{props.get('brand', '')} {props.get('model', '')}"
                year = int(props.get('year', 0))
                mileage = int(props.get('mileage_km', 0))
                engine = str(props.get('engine_type', '')).lower()
                
                cars.append({
                    'title': title, 'link': link, 'price': price_usd,
                    'year': year, 'mileage': mileage, 'engine': engine
                })
            except: continue
            
        progress_bar.progress(page / max_pages)
        
    status_text.text(f"Сбор завершен! Найдено сырых объявлений: {len(cars)}")
    return cars

def score_cars(cars, filters, weights, model_prefs):
    current_year = datetime.datetime.now().year
    scored_cars = []
    
    for car in cars:
        car_model_score = 0
        matched = False
        for model_name, score in model_prefs.items():
            if model_name in car['title']:
                car_model_score = score
                matched = True
                break
                
        if not matched: continue
        if car['price'] > filters['max_price']: continue
        if car['mileage'] > filters['max_mileage']: continue
        if car['year'] < filters['min_year']: continue
        if filters['engine'] and filters['engine'] not in car['engine']: continue
        
        price_score = max(0, (filters['max_price'] - car['price']) / filters['max_price'] * 100)
        mileage_score = max(0, (filters['max_mileage'] - car['mileage']) / filters['max_mileage'] * 100)
        
        year_diff = current_year - filters['min_year']
        if year_diff <= 0: year_score = 100 if car['year'] >= filters['min_year'] else 0
        else: year_score = max(0, (car['year'] - filters['min_year']) / year_diff * 100)
            
        total_score = (
            price_score * weights['price_weight'] +
            mileage_score * weights['mileage_weight'] +
            year_score * weights['year_weight'] +
            car_model_score * weights['model_weight']
        )
        
        car['score'] = round(total_score, 2)
        scored_cars.append(car)
        
    scored_cars.sort(key=lambda x: x['score'], reverse=True)
    return scored_cars

# --- ВЕБ-ИНТЕРФЕЙС ---
st.title("🚗 Умный поиск идеального авто на av.by")

# БОКОВАЯ ПАНЕЛЬ С НАСТРОЙКАМИ
with st.sidebar:
    st.header("🛠 Жесткие фильтры")
    max_price = st.number_input("Максимальная цена ($)", min_value=1000, max_value=100000, value=20000, step=500)
    max_mileage = st.number_input("Максимальный пробег (км)", min_value=0, max_value=500000, value=180000, step=10000)
    min_year = st.number_input("Минимальный год", min_value=2000, max_value=2026, value=2022)
    max_pages = st.slider("Сколько страниц сайта проверять?", 1, 15, 5)

    st.markdown("---")
    st.header("⚖️ Приоритеты (Веса)")
    st.caption("Определите, что для вас важнее при выставлении оценки (сумма не обязана быть равна 1, алгоритм всё учтёт).")
    w_price = st.slider("Важность Цены", 0.0, 1.0, 0.4, 0.1)
    w_mileage = st.slider("Важность Пробега", 0.0, 1.0, 0.3, 0.1)
    w_model = st.slider("Важность Модели", 0.0, 1.0, 0.2, 0.1)
    w_year = st.slider("Важность Года", 0.0, 1.0, 0.1, 0.1)

    st.markdown("---")
    st.header("⭐ Оценка конкретных моделей")
    st.caption("Оцените модели от 0 (не хочу) до 100 (идеал)")
    pref_3008 = st.slider("Peugeot 3008", 0, 100, 100)
    pref_5008 = st.slider("Peugeot 5008", 0, 100, 90)
    pref_4008 = st.slider("Peugeot 4008", 0, 100, 80)
    pref_2008 = st.slider("Peugeot 2008", 0, 100, 60)

    start_search = st.button("🚀 Начать поиск", type="primary", use_container_width=True)

# ГЛАВНОЕ ОКНО РЕЗУЛЬТАТОВ
if start_search:
    base_url = "https://cars.av.by/filter?brands[0][brand]=989&models[0][brand]=989&models[0][model]=2616&models[1][brand]=989&models[1][model]=2177&models[2][brand]=989&models[2][model]=2617&models[3][brand]=989&models[3][model]=2283&year[min]=2022&year[max]=2024&price_usd[max]=20000&engine_type[0]=5&engine_type[1]=6"
    
    # Формируем словари на основе того, что пользователь ввел в интерфейсе
    filters = {"max_price": max_price, "max_mileage": max_mileage, "min_year": min_year, "engine": "дизель"}
    weights = {"price_weight": w_price, "mileage_weight": w_mileage, "model_weight": w_model, "year_weight": w_year}
    model_prefs = {"3008": pref_3008, "5008": pref_5008, "4008": pref_4008, "2008": pref_2008}
    
    with st.spinner('Подключаемся к серверу...'):
        raw_cars = parse_cars(base_url, max_pages)
        
    if raw_cars:
        best_cars = score_cars(raw_cars, filters, weights, model_prefs)
        
        st.success(f"Анализ завершен! Найдено идеальных машин: {len(best_cars)}")
        
        # Красивый вывод карточками
        for i, car in enumerate(best_cars):
            with st.container():
                col1, col2 = st.columns([1, 4])
                
                with col1:
                    # Рисуем кружок с оценкой
                    st.metric(label="Идеальность", value=f"{car['score']} / 100")
                
                with col2:
                    st.subheader(f"[{car['title']}]({car['link']})")
                    st.write(f"💵 **Цена:** {car['price']} $  |  🛣️ **Пробег:** {car['mileage']} км  |  📅 **Год:** {car['year']}  |  ⚙️ {car['engine'].capitalize()}")
                    
                st.divider()
    else:
        st.error("Не удалось найти машины. Попробуйте изменить параметры или увеличить количество страниц.")
else:
    st.info("👈 Настройте фильтры в боковом меню и нажмите «Начать поиск».")