# utils/option_utils.py
import math
import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq

def bs_price(S, K, T, sigma, r=0.0, q=0.0, option_type="call"):
    """
    Black-Scholes price with continuous dividend yield q.
    """
    if T <= 0 or sigma <= 0:
        if option_type.lower().startswith('c') or option_type.lower()=='call':
            return max(0.0, S*math.exp(-q*T) - K*math.exp(-r*T))
        else:
            return max(0.0, K*math.exp(-r*T) - S*math.exp(-q*T))

    d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2)*T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma*math.sqrt(T)
    if option_type.lower().startswith('c') or option_type.lower()=='call':
        return S*math.exp(-q*T)*norm.cdf(d1) - K*math.exp(-r*T)*norm.cdf(d2)
    else:
        return K*math.exp(-r*T)*norm.cdf(-d2) - S*math.exp(-q*T)*norm.cdf(-d1)

def black_scholes_iv(S, K, T, price, r=0.0, q=0.0, option_type="call"):
    """
    Robust implied vol via Brent root finder on bs_price(sigma) - price = 0.
    Returns np.nan if not solvable.
    """
    if price is None or np.isnan(price):
        return np.nan
    if T <= 0:
        return np.nan
    # quick bounds check: intrinsic <= price <= S maybe
    intrinsic = max(0.0, S*math.exp(-q*T) - K*math.exp(-r*T)) if option_type.lower().startswith('c') else max(0.0, K*math.exp(-r*T) - S*math.exp(-q*T))
    if price < intrinsic * 0.9:
        return np.nan

    def objective(vol):
        return bs_price(S, K, T, vol, r, q, option_type) - price

    try:
        # bracket for brentq: try expanding upper bound if needed
        low, high = 1e-6, 5.0
        f_low, f_high = objective(low), objective(high)
        # if sign not different, try to adjust high
        if f_low * f_high > 0:
            # try higher upper bound
            high = 10.0
            f_high = objective(high)
            if f_low * f_high > 0:
                return np.nan
        iv = brentq(objective, low, high, maxiter=200, xtol=1e-6)
        return float(iv)
    except Exception:
        try:
            # fallback: simple bisection for stability
            low, high = 1e-6, 5.0
            for _ in range(80):
                mid = 0.5*(low+high)
                if objective(mid) > 0:
                    high = mid
                else:
                    low = mid
            return float(0.5*(low+high))
        except Exception:
            return np.nan
