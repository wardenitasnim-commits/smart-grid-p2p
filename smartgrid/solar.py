"""
Modèle physique simplifié de la production photovoltaïque et de la météo simulée.
Sert à (1) simuler les compteurs et (2) générer les données d'entraînement de l'IA.
"""
import math
import random

# Pas de 30 minutes entre 6h et 20h (29 mesures par jour)
HOURS = [6 + 0.5 * i for i in range(29)]


def clear_sky(hour: float) -> float:
    """Ensoleillement par ciel dégagé : courbe en cloche centrée à 13h (0 la nuit)."""
    if hour < 6 or hour > 20:
        return 0.0
    x = (hour - 13) / 3.5
    return math.exp(-x * x)


def ambient_temp(hour: float, base_temp: float) -> float:
    """Température ambiante : maximale vers 15h."""
    return base_temp + 8 * math.exp(-(((hour - 15) / 4) ** 2))


def pv_output_per_kwp(hour: float, cloud: float, temp: float, noise: float = 1.0) -> float:
    """
    Production (kW) par kWc installé.
    - le nuage (0 = ciel clair, 1 = couvert) réduit la production jusqu'à 75 %
    - la chaleur réduit légèrement le rendement (-0,4 % par °C au-dessus de 25 °C)
    - noise : petit bruit de mesure (± 3 %)
    """
    cs = clear_sky(hour)
    if cs == 0.0:
        return 0.0
    efficiency = 1 - 0.004 * (temp - 25)
    return max(0.0, cs * (1 - 0.75 * cloud) * efficiency * noise)


class Weather:
    """Météo simulée : la couverture nuageuse évolue progressivement (processus autorégressif)."""

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)  # générateur indépendant du reste de la simulation
        self.cloud = 0.3
        self.base_temp = 22.0

    def new_day(self):
        self.base_temp = self.rng.uniform(16, 30)
        self.cloud = self.rng.uniform(0.1, 0.6)

    def sample(self, hour: float):
        self.cloud = min(1.0, max(0.0, 0.85 * self.cloud + 0.15 * self.rng.uniform(0, 1)
                                  + self.rng.gauss(0, 0.05)))
        temp = ambient_temp(hour, self.base_temp) + self.rng.gauss(0, 0.5)
        return self.cloud, temp
