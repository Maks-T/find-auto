from curl_cffi import requests
from bs4 import BeautifulSoup
import json
import datetime
import time
import os
import glob

def load_config(filename='config.json'):
    with open(filename, 'r', encoding='utf-8') as f:
        return json.load(f)

def parse_cars(config, max_pages=5):
    """Парсит страницы сайта av.by (извлекает JSON из кода)"""
    base_url = config['base_url']
    cars = []
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://av.by/"
    }
    
    for page in range(1, max_pages + 1):
        url = f"{base_url}&page={page}"
        print(f"Скачиваю страницу {page}...")
        
        success = False
        # Делаем 3 попытки скачивания (защита от таймаутов)
        for attempt in range(3):
            try:
                response = requests.get(url, impersonate="chrome120", headers=headers, timeout=20)
                if response.status_code == 200:
                    success = True
                    break
            except Exception as e:
                print(f"  [Попытка {attempt+1}] Задержка сети, пробуем еще раз...")
                time.sleep(2)
                
        if not success:
            print(f"Не удалось загрузить страницу {page}. Идем дальше.")
            break

        soup = BeautifulSoup(response.text, 'html.parser')
        script_tag = soup.find('script', id='__NEXT_DATA__')
        
        if not script_tag:
            print("Объявления закончились или сработала защита.")
            break
            
        json_data = json.loads(script_tag.string)
        adverts = json_data.get('props', {}).get('initialState', {}).get('filter', {}).get('main', {}).get('adverts', [])
        
        if not adverts:
            print("Объявлений больше нет.")
            break
            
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
                    'title': title,
                    'link': link,
                    'price': price_usd,
                    'year': year,
                    'mileage': mileage,
                    'engine': engine
                })
            except:
                continue
                
    return cars

def score_cars(cars, config):
    """Фильтрует машины и выставляет им балл для ранжирования"""
    filters = config['filters']
    weights = config['scoring_weights']
    model_prefs = config['model_preferences']
    current_year = datetime.datetime.now().year
    
    scored_cars = []
    
    for car in cars:
        # --- БЛОК 1: ОПРЕДЕЛЕНИЕ БАЛЛА ЗА МОДЕЛЬ И ЖЕСТКИЙ ФИЛЬТР ---
        car_model_score = 0
        matched = False
        
        for model_name, score in model_prefs.items():
            if model_name in car['title']:
                car_model_score = score
                matched = True
                break
                
        if not matched: continue # Пропускаем, если модель вообще не из нашего списка
            
        if car['price'] > filters['max_price']: continue
        if car['mileage'] > filters['max_mileage']: continue
        if car['year'] < filters['min_year']: continue
        if filters['engine'] and filters['engine'] not in car['engine']: continue
        
        # --- БЛОК 2: МАТЕМАТИКА РАНЖИРОВАНИЯ ---
        price_score = max(0, (filters['max_price'] - car['price']) / filters['max_price'] * 100)
        mileage_score = max(0, (filters['max_mileage'] - car['mileage']) / filters['max_mileage'] * 100)
        
        year_diff = current_year - filters['min_year']
        if year_diff <= 0:
            year_score = 100 if car['year'] >= filters['min_year'] else 0
        else:
            year_score = max(0, (car['year'] - filters['min_year']) / year_diff * 100)
            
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

def save_log(all_cars_count, best_cars):
    """Сохраняет результаты в папку logs и удаляет старые логи, оставляя только 20 последних"""
    log_dir = "logs"
    os.makedirs(log_dir, exist_ok=True) # Создаем папку, если ее нет
    
    now = datetime.datetime.now()
    # Формируем имя файла, например: search_2024-05-20_14-30-05.log
    filename = f"search_{now.strftime('%Y-%m-%d_%H-%M-%S')}.log"
    filepath = os.path.join(log_dir, filename)
    
    # 1. Записываем данные в файл
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(f"Дата и время поиска: {now.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Собрано сырых объявлений: {all_cars_count}\n")
        f.write(f"Прошли жесткие фильтры: {len(best_cars)}\n")
        f.write("=" * 60 + "\n\n")
        
        # В лог мы пишем ВООБЩЕ ВСЕ прошедшие фильтр машины
        for i, car in enumerate(best_cars, 1):
            f.write(f"{i}. Оценка: {car['score']} баллов | {car['title']}\n")
            f.write(f"   Цена: {car['price']}$ | Пробег: {car['mileage']} км | Год: {car['year']} г. | Двигатель: {car['engine']}\n")
            f.write(f"   Ссылка: {car['link']}\n\n")
            
    # 2. Ротация логов (оставляем только 20 последних)
    # Получаем список всех логов
    log_files = glob.glob(os.path.join(log_dir, "*.log"))
    # Сортируем по времени создания (самые старые в начале списка)
    log_files.sort(key=os.path.getmtime)
    
    if len(log_files) > 20:
        # Берем все файлы КРОМЕ 20 самых новых и удаляем их
        files_to_delete = log_files[:-20]
        for old_file in files_to_delete:
            try:
                os.remove(old_file)
            except Exception as e:
                print(f"Ошибка при удалении старого лога {old_file}: {e}")
                
    return filepath

if __name__ == "__main__":
    print("Загрузка конфига...")
    config = load_config('config.json')
    
    all_cars = parse_cars(config, max_pages=5)
    print(f"\nВсего собрано объявлений (до жестких фильтров): {len(all_cars)}")
    
    best_cars = score_cars(all_cars, config)
    print(f"--- ТОП ИНТЕРЕСУЮЩИХ АВТО (Прошли фильтры: {len(best_cars)}) ---\n")
    
    # В терминал выводим только ТОП-15, чтобы не засорять экран
    for i, car in enumerate(best_cars[:15], 1):
        print(f"{i}. Оценка: {car['score']} баллов | {car['title']}")
        print(f"   Цена: {car['price']}$ | Пробег: {car['mileage']} км | Год: {car['year']} г. | Двигатель: {car['engine']}")
        print(f"   Ссылка: {car['link']}\n")
        
    # Сохраняем в лог ВСЕ результаты
    saved_file = save_log(len(all_cars), best_cars)
    print(f"\n[+] Полный отчет сохранен в файл: {saved_file}")