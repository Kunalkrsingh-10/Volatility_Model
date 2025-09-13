# models/heston_calibrator.py
import numpy as np
import QuantLib as ql
from scipy.optimize import differential_evolution
import warnings

class HestonCalibrator:
    def __init__(self, r=0.05, dividend=0.0):
        self.calibrated_params = {}
        self.r = r
        self.dividend = dividend

    def calibrate(self, options_df, spot_price):
        """
        options_df: DataFrame with columns ['expiry'(datetime), 'strike', 'close']
        Returns dict expiry -> (kappa, theta, sigma, rho, v0)
        """
        results = {}
        expiries = sorted(options_df['expiry'].unique())

        for expiry in expiries:
            e_df = options_df[options_df['expiry'] == expiry].dropna(subset=['strike','close'])
            strikes = e_df['strike'].values
            mkt = e_df['close'].values
            if len(strikes) < 3:
                results[expiry] = None
                continue

            T = max(1e-4, (expiry - options_df['expiry'].min()).days / 365.0)
            def objective(params):
                kappa, theta, sigma, rho, v0 = params
                errs = []
                for K, P in zip(strikes, mkt):
                    try:
                        pr = self.heston_price(spot_price, K, T, kappa, theta, sigma, rho, v0)
                        errs.append((pr - P)**2)
                    except Exception:
                        errs.append(1e6)
                return np.mean(errs)

            bounds = [(0.01,10),(1e-4,2.0),(1e-4,2.0),(-0.99,0.99),(1e-4,1.0)]
            try:
                res = differential_evolution(objective, bounds, maxiter=25, polish=True, seed=1)
                results[expiry] = tuple(res.x)
            except Exception as e:
                warnings.warn(f"Heston cal failed for {expiry}: {e}")
                results[expiry] = None
        self.calibrated_params = results
        return results

    def heston_price(self, S, K, T, kappa, theta, sigma, rho, v0):
        """Return European call price under Heston via QuantLib"""
        # Basic guards
        if T <= 0:
            return max(S-K,0)
        daycount = ql.Actual365Fixed()
        today = ql.Date.todaysDate()
        settlement = today
        spot_handle = ql.QuoteHandle(ql.SimpleQuote(float(S)))
        flat_ts = ql.YieldTermStructureHandle(ql.FlatForward(settlement, self.r, daycount))
        div_ts = ql.YieldTermStructureHandle(ql.FlatForward(settlement, self.dividend, daycount))

        kappa = float(max(1e-4, min(100.0, kappa)))
        theta = float(max(1e-6, min(10.0, theta)))
        sigma = float(max(1e-6, min(10.0, sigma)))
        rho = float(max(-0.999, min(0.999, rho)))
        v0 = float(max(1e-6, min(10.0, v0)))

        process = ql.HestonProcess(flat_ts, div_ts, spot_handle, v0, kappa, theta, sigma, rho)
        model = ql.HestonModel(process)
        engine = ql.AnalyticHestonEngine(model)

        expiry_date = settlement + int(T*365)
        payoff = ql.PlainVanillaPayoff(ql.Option.Call, float(K))
        ex = ql.EuropeanExercise(expiry_date)
        option = ql.EuropeanOption(payoff, ex)
        option.setPricingEngine(engine)
        price = option.NPV()
        if price <= 0:
            return max(S-K,0)
        return float(price)
