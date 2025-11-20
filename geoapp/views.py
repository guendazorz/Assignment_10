import os
import random
import requests
from datetime import datetime

from django.shortcuts import render, redirect
from django.contrib import messages

from .forms import ContinentForm
from pymongo import MongoClient


def get_mongo_collection():
    """Connect to MongoDB using values from .env."""
    host = os.getenv('MONGO_HOST', 'localhost')
    port = int(os.getenv('MONGO_PORT', '27017'))
    db_name = os.getenv('MONGO_DB', 'geo_weather')
    collection_name = os.getenv('MONGO_COLLECTION', 'searches')

    client = MongoClient(host, port)
    db = client[db_name]
    return db[collection_name]


def continent_view(request):
    """Show form and handle continent selection."""
    if request.method == 'POST':
        form = ContinentForm(request.POST)
        if form.is_valid():
            continent = form.cleaned_data['continent']
            return redirect('search_results', continent=continent)
    else:
        form = ContinentForm()

    return render(request, 'continent_form.html', {'form': form})

def search_results_view(request, continent):
    """Call REST Countries, then OpenWeather, then store results in MongoDB.
       If OpenWeather returns 401, fall back to Open-Meteo using lat/lon."""
    api_key = os.getenv('OPENWEATHERMAP_API_KEY')
    if not api_key:
        messages.error(request, "OpenWeatherMap API key not configured.")
        return redirect('continent_form')

    # 1. Call REST Countries API
    countries_url = f"https://restcountries.com/v3.1/region/{continent}"
    try:
        resp = requests.get(countries_url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        messages.error(request, f"Error fetching countries: {e}")
        return redirect('continent_form')

    if not data:
        messages.error(request, "No countries found for this continent.")
        return redirect('continent_form')

    # Filter to countries that have capitals
    countries_with_capital = [
        country for country in data
        if 'capital' in country and country['capital']
    ]

    if len(countries_with_capital) < 5:
        messages.error(request, "Not enough countries with capitals found.")
        return redirect('continent_form')

    selected_countries = random.sample(countries_with_capital, 5)

    results = []

    # 2. For each country, call OpenWeatherMap for the capital
    #    If we get 401, fall back to Open-Meteo using lat/lon
    for c in selected_countries:
        name = c.get('name', {}).get('common', 'Unknown')
        capital = c.get('capital', ['Unknown'])[0]
        population = c.get('population', 'Unknown')
        latlng = c.get('latlng', [])

        city_query = capital
        weather_url = (
            f"https://api.openweathermap.org/data/2.5/weather"
            f"?q={city_query}&appid={api_key}&units=metric"
        )

        weather_info = {
            'temperature': None,
            'description': None,
            'success': False,
            'error': None,
            'source': 'OpenWeatherMap',
        }

        try:
            w_resp = requests.get(weather_url, timeout=10)
            if w_resp.status_code == 200:
                w_data = w_resp.json()
                main = w_data.get('main', {})
                weather_desc = w_data.get('weather', [{}])[0].get('description', 'N/A')

                weather_info['temperature'] = main.get('temp')
                weather_info['description'] = weather_desc
                weather_info['success'] = True

            elif w_resp.status_code == 401 and len(latlng) >= 2:
                # ---- FALLBACK: Open-Meteo (no API key required) ----
                lat, lon = latlng[0], latlng[1]
                om_url = (
                    "https://api.open-meteo.com/v1/forecast"
                    f"?latitude={lat}&longitude={lon}&current_weather=true"
                )
                try:
                    om_resp = requests.get(om_url, timeout=10)
                    if om_resp.status_code == 200:
                        om_data = om_resp.json()
                        cw = om_data.get("current_weather", {})
                        weather_info['temperature'] = cw.get('temperature')
                        # simple description using windspeed; Open-Meteo doesn’t give text desc
                        weather_info['description'] = (
                            f"Open-Meteo, wind {cw.get('windspeed')} km/h"
                        )
                        weather_info['success'] = True
                        weather_info['source'] = 'Open-Meteo (fallback)'
                    else:
                        weather_info['error'] = (
                            f"OpenWeather 401; Open-Meteo status {om_resp.status_code}"
                        )
                except requests.RequestException as e2:
                    weather_info['error'] = f"OpenWeather 401; Open-Meteo error {e2}"

            else:
                weather_info['error'] = f"OpenWeather status {w_resp.status_code}"

        except requests.RequestException as e:
            weather_info['error'] = str(e)

        results.append({
            'country': name,
            'capital': capital,
            'population': population,
            'latlng': latlng,
            'weather': weather_info,
        })

    # 3. Store in MongoDB
    collection = get_mongo_collection()
    doc = {
        'continent': continent,
        'timestamp': datetime.utcnow(),
        'results': results,
    }
    collection.insert_one(doc)

    context = {
        'continent': continent,
        'results': results,
    }
    return render(request, 'search_results.html', context)




def history_view(request):
    """Show last 10 searches stored in MongoDB."""
    collection = get_mongo_collection()
    cursor = collection.find().sort('timestamp', -1).limit(10)

    history = list(cursor)

    context = {
        'history': history,
    }
    return render(request, 'history.html', context)


# Create your views here.
