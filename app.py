
import logging
import sqlite3
import pandas as pd
import numpy as np
import datetime as dt
import math
from datetime import date
import dash
from dash import dcc, html, dash_table
from dash.dependencies import Input, Output, State
from utils.option_utils import black_scholes_iv, bs_price
from models.heston_calibrator import HestonCalibrator
from models.sabr_calibrator import SABRCalibrator
from models.localvol_calibrator import LocalVolCalibrator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

DB_PATH = "market_data_new.db"
CONTRACTS_PATH = "contracts1.csv"
PRICE_COL_CANDIDATES = ["ltp", "last_price", "close"]
BID_COL_CANDIDATES = ["bid", "bp1", "buy_price"]
ASK_COL_CANDIDATES = ["ask", "ap1", "sell_price"]
RISK_FREE_RATE = 0.05
DIVIDEND_YIELD = 0.0
MIN_T_DAYS = 1
RECALIBRATION_INTERVAL = 10  # minutes

def load_contracts():
    try:
        contracts_df = pd.read_csv(CONTRACTS_PATH, dtype=str)
        contracts_df['token'] = pd.to_numeric(contracts_df['token'], errors='coerce').astype('Int64')
        contracts_df['strike'] = pd.to_numeric(contracts_df['strike'], errors='coerce')
        contracts_df['expiry'] = pd.to_datetime(contracts_df['expiry'], errors='coerce').dt.date
        contracts_df['option_type'] = contracts_df['option_type'].str.upper().str.strip()
        contracts_df = contracts_df[['token', 'expiry', 'strike', 'option_type', 'symbol']]
        logging.info(f"Contracts loaded: {len(contracts_df)} rows")
        return contracts_df
    except Exception as e:
        logging.error(f"Error loading contracts: {e}")
        return pd.DataFrame()

contracts_df = load_contracts()

def get_mid_price(row, bid_cols, ask_cols, price_col):
    bid, ask = None, None
    for c in bid_cols:
        if c in row and pd.notna(row[c]) and row[c] > 0:
            bid = float(row[c])
            break
    for c in ask_cols:
        if c in row and pd.notna(row[c]) and row[c] > 0:
            ask = float(row[c])
            break
    if bid is not None and ask is not None:
        return (bid + ask) / 2.0, 'mid'
    if price_col in row and pd.notna(row[price_col]):
        return float(row[price_col]), 'ltp'
    return None, 'none'

def extract_synthetic_spot(df_opts, selected_expiry):
    try:
        df_expiry = df_opts[df_opts['expiry'] == selected_expiry].copy()
        if df_expiry.empty:
            return None
        pivot = df_expiry.pivot_table(index='strike', columns='option_type', values='price', aggfunc='last')
        if 'CE' not in pivot.columns or 'PE' not in pivot.columns:
            return None
        valid_strikes = pivot[(pivot['CE'].notna()) & (pivot['PE'].notna())].index
        spots = []
        for strike in valid_strikes:
            call_p = pivot.loc[strike, 'CE']
            put_p = pivot.loc[strike, 'PE']
            spots.append(call_p - put_p + strike)
        return np.median(spots)
    except Exception as e:
        logging.error(f"extract_synthetic_spot error: {e}")
        return None

def load_market_data():
    try:
        conn = sqlite3.connect(DB_PATH)
        md = pd.read_sql("SELECT * FROM market_data", conn, parse_dates=['timestamp', 'exc_timestamp'])
        conn.close()
        md['token'] = pd.to_numeric(md['token'], errors='coerce').astype('Int64')

        md_latest = md.sort_values('timestamp').groupby('token').last().reset_index()
        df = md_latest.merge(contracts_df, on='token', how='inner')

        price_col = next((c for c in PRICE_COL_CANDIDATES if c in df.columns), None)
        bid_cols = [c for c in BID_COL_CANDIDATES if c in df.columns]
        ask_cols = [c for c in ASK_COL_CANDIDATES if c in df.columns]

        df['price'] = 0.0
        df['price_quality'] = 'none'
        for idx, row in df.iterrows():
            mid_price, qual = get_mid_price(row, bid_cols, ask_cols, price_col)
            if mid_price is not None:
                df.at[idx, 'price'] = mid_price
                df.at[idx, 'price_quality'] = qual

        df["volume"] = pd.to_numeric(df.get("volume", 0), errors="coerce").fillna(0).astype(int)
        df["oi"] = pd.to_numeric(df.get("oi", 0), errors="coerce").fillna(0).astype(int)

        df_opts = df[df['price_quality'] != 'none'].copy()

        spot_price = None
        if not df_opts.empty:
            expiries = df_opts['expiry'].dropna().unique()
            if expiries.size > 0:
                nearest_exp = min(expiries)
                spot_price = extract_synthetic_spot(df_opts, nearest_exp)

        if spot_price is None and not df_opts.empty:
            strikes = df_opts['strike'].dropna().unique()
            if strikes.size > 0:
                spot_price = np.median(strikes)
                logging.info(f"Estimated spot from strikes: {spot_price}")

        logging.info(f"Market data loaded: {len(df_opts)} options, spot={spot_price}")
        return df_opts, spot_price
    except Exception as e:
        logging.error(f"Error loading market data: {e}", exc_info=True)
        return pd.DataFrame(), None

# Cache model instances
model_cache = {
    'heston': HestonCalibrator(r=RISK_FREE_RATE, dividend=DIVIDEND_YIELD),
    'sabr': SABRCalibrator(beta=0.5),
    'localvol': LocalVolCalibrator(r=RISK_FREE_RATE, q=DIVIDEND_YIELD),
}

app = dash.Dash(__name__)
app.title = "Live NIFTY Options IV Dashboard"
app.layout = html.Div([
    html.H2("Live NIFTY IV Dashboard", style={"textAlign": "center"}),
    html.Div([
        html.Div([
            html.Label("View Mode:"),
            dcc.Tabs(id="view-tabs", value="live", children=[
                dcc.Tab(label="Live IV", value="live"),
                dcc.Tab(label="Forward IV", value="forward")
            ])
        ], style={"width": "15%", "display": "inline-block"}),
        html.Div([
            html.Label("Expiry:"),
            dcc.Dropdown(id="expiry-dropdown", placeholder="Select expiry")
        ], style={"width": "20%", "display": "inline-block", "marginLeft": "10px"}),
        html.Div([
            html.Label("Model:"),
            dcc.Dropdown(
                id="model-dropdown",
                options=[
                    {"label": "Black–Scholes (market IV)", "value": "BSM"},
                    {"label": "SABR (calibrated to market IV)", "value": "SABR"},
                    {"label": "Heston (calibrated price → IV)", "value": "Heston"},
                    {"label": "Local Vol (from market IV surface)", "value": "LocalVol"},
                ],
                value="BSM",
                clearable=False
            )
        ], style={"width": "25%", "display": "inline-block", "marginLeft": "10px"}),
        html.Div([
            html.Label("Forward Minutes:", id="forward-label"),
            html.Div([
                dcc.Input(
                    id="forward-minutes",
                    type="number",
                    value=60,
                    min=1,
                    max=375,
                    step=1,
                    style={"width": "70px"}
                ),
                html.Button("Calculate", id="forward-submit", style={"marginLeft": "5px"})
            ])
        ], style={"width": "20%", "display": "inline-block", "marginLeft": "10px"})
    ], style={"marginBottom": "12px"}),
    dcc.Store(id="forward-trigger", data=0),
    dcc.Interval(id="interval-component", interval=60*1000, n_intervals=0),
    dcc.Graph(id="iv-smile-chart", style={"height": "520px"}),
    html.H4("Option Chain (selected expiry)"),
    dash_table.DataTable(
        id="iv-table",
        columns=[
            {"name": "Strike", "id": "strike", "type": "numeric"},
            {"name": "Call Price", "id": "call_price", "type": "numeric", "format": {"specifier": ".2f"}},
            {"name": "Call IV (BSM)", "id": "call_iv_bsm", "type": "numeric", "format": {"specifier": ".4f"}},
            {"name": "Call IV (Model)", "id": "call_iv_model", "type": "numeric", "format": {"specifier": ".4f"}},
            {"name": "Put Price", "id": "put_price", "type": "numeric", "format": {"specifier": ".2f"}},
            {"name": "Put IV (BSM)", "id": "put_iv_bsm", "type": "numeric", "format": {"specifier": ".4f"}},
            {"name": "Put IV (Model)", "id": "put_iv_model", "type": "numeric", "format": {"specifier": ".4f"}},
            {"name": "Volume", "id": "volume", "type": "numeric"},
            {"name": "Quality", "id": "price_quality"}
        ],
        page_size=25,
        style_cell={"textAlign": "center"},
        style_table={"overflowX": "auto"},
        style_data_conditional=[
            {'if': {'filter_query': '{price_quality} contains "mid"'},
             'backgroundColor': '#d4edda'},
            {'if': {'filter_query': '{price_quality} contains "ltp"'},
             'backgroundColor': '#fff3cd'}
        ]
    ),
    html.Div(id="status", style={"marginTop": "8px", "color": "#444"})
])

@app.callback(
    Output("forward-trigger", "data"),
    Input("forward-submit", "n_clicks"),
    prevent_initial_call=True
)
def trigger_forward_calculation(n_clicks):
    if n_clicks:
        return n_clicks
    return 0

# @app.callback(
#     [Output("expiry-dropdown", "options"),
#      Output("expiry-dropdown", "value")],
#     Input("interval-component", "n_intervals")
# )
# def update_expiries(_n):
#     try:
#         df_opts, _ = load_market_data()
#         if df_opts.empty:
#             return [], None
#         expiries = df_opts["expiry"].dropna().unique()
#         expiries = sorted(expiries)
#         options = [{"label": e.strftime("%d-%b-%Y"), "value": e.strftime("%Y-%m-%d")} for e in expiries]
#         value = options[0]["value"] if options else None
#         return options, value
#     except Exception as e:
#         logging.error(f"Error updating expiries: {e}")
#         return [], None
@app.callback(
    [Output("expiry-dropdown", "options"),
     Output("expiry-dropdown", "value")],
    Input("interval-component", "n_intervals")
)
def update_expiries(_n):
    try:
        df_opts, _ = load_market_data()
        if df_opts.empty:
            return [], None
        expiries = df_opts["expiry"].dropna().unique()
        expiries = sorted([e for e in expiries if e > date.today()])
        options = [{"label": e.strftime("%d-%b-%Y"), "value": e.strftime("%Y-%m-%d")} for e in expiries]
        value = options[0]["value"] if options else None
        return options, value
    except Exception as e:
        logging.error(f"Error updating expiries: {e}")
        return [], None
@app.callback(
    [Output("iv-smile-chart", "figure"),
     Output("iv-table", "data"),
     Output("status", "children")],
    [Input("expiry-dropdown", "value"),
     Input("model-dropdown", "value"),
     Input("view-tabs", "value"),
     Input("forward-trigger", "data")],
    [State("forward-minutes", "value"),
     State("interval-component", "n_intervals")]
)
def update_iv(selected_expiry_iso, model_name, view_mode, forward_trigger, forward_minutes, _n):
    try:
        df_opts, spot = load_market_data()
        if df_opts.empty:
            return {"data": [], "layout": {"title": "No market data"}}, [], "No market data in DB"

        if selected_expiry_iso is None:
            return {"data": [], "layout": {"title": "Select an expiry"}}, [], "No expiry selected"

        selected_expiry = pd.to_datetime(selected_expiry_iso).date()
        df = df_opts[df_opts["expiry"] == selected_expiry].copy()
        if df.empty:
            return {"data": [], "layout": {"title": f"No data for {selected_expiry_iso}"}}, [], f"No data for {selected_expiry_iso}"

        if spot is None or math.isnan(spot):
            spot = extract_synthetic_spot(df_opts, selected_expiry)
            if spot is None:
                strikes = df['strike'].dropna().unique()
                if len(strikes) > 0:
                    spot = np.median(strikes)

        if spot is None:
            return {"data": [], "layout": {"title": "Cannot determine spot price"}}, [], "Cannot determine spot price"

        pivot = df.pivot_table(index="strike", columns="option_type", values="price", aggfunc="last")
        strikes = sorted([float(s) for s in pivot.index.tolist()])
        today = date.today()
        days_to_exp = max((selected_expiry - today).days, MIN_T_DAYS)
        T = days_to_exp / 365.0

        call_iv_bsm, put_iv_bsm = {}, {}
        call_iv_model, put_iv_model = {}, {}
        call_price_map, put_price_map, vol_map, quality_map = {}, {}, {}, {}

        # Calculate BSM IVs
        for K in strikes:
            call_price = float(pivot.loc[K]["CE"]) if ("CE" in pivot.columns and not pd.isna(pivot.loc[K]["CE"])) else np.nan
            put_price = float(pivot.loc[K]["PE"]) if ("PE" in pivot.columns and not pd.isna(pivot.loc[K]["PE"])) else np.nan
            call_price_map[K] = call_price
            put_price_map[K] = put_price

            call_rows = df[(df["strike"] == K) & (df["option_type"] == "CE")]
            put_rows = df[(df["strike"] == K) & (df["option_type"] == "PE")]
            call_quality = call_rows["price_quality"].iloc[0] if len(call_rows) > 0 else 'none'
            put_quality = put_rows["price_quality"].iloc[0] if len(put_rows) > 0 else 'none'
            quality_map[K] = f"C:{call_quality}/P:{put_quality}"

            if not pd.isna(call_price) and call_price > 0:
                call_iv = black_scholes_iv(spot, K, T, call_price, RISK_FREE_RATE, DIVIDEND_YIELD, "call")
                if not np.isnan(call_iv) and 0.01 < call_iv < 3.0:
                    call_iv_bsm[K] = call_iv
            if not pd.isna(put_price) and put_price > 0:
                put_iv = black_scholes_iv(spot, K, T, put_price, RISK_FREE_RATE, DIVIDEND_YIELD, "put")
                if not np.isnan(put_iv) and 0.01 < put_iv < 3.0:
                    put_iv_bsm[K] = put_iv

            vol_ce = int(call_rows["volume"].sum()) if len(call_rows) > 0 else 0
            vol_pe = int(put_rows["volume"].sum()) if len(put_rows) > 0 else 0
            vol_map[K] = vol_ce + vol_pe

        # Select model IVs
        if model_name == "BSM":
            call_iv_model = call_iv_bsm.copy()
            put_iv_model = put_iv_bsm.copy()

        elif model_name == "SABR":
            valid_iv_data = []
            for K in strikes:
                if K in call_iv_bsm and K in put_iv_bsm:
                    avg_iv = (call_iv_bsm[K] + put_iv_bsm[K]) / 2.0
                    valid_iv_data.append({"strike": float(K), "T": T, "iv": avg_iv})
                elif K in call_iv_bsm:
                    valid_iv_data.append({"strike": float(K), "T": T, "iv": call_iv_bsm[K]})
                elif K in put_iv_bsm:
                    valid_iv_data.append({"strike": float(K), "T": T, "iv": put_iv_bsm[K]})

            if len(valid_iv_data) >= 4:
                market_iv_df = pd.DataFrame(valid_iv_data)
                forward = spot * math.exp((RISK_FREE_RATE - DIVIDEND_YIELD) * T)
                try:
                    sabr_result = model_cache['sabr'].calibrate(
                        F=forward,
                        strikes=market_iv_df['strike'].values,
                        T=T,
                        market_vols=market_iv_df['iv'].values
                    )
                except RuntimeError as e:
                    logging.warning(f"SABR calibration failed: {e}")
                    call_iv_model = call_iv_bsm.copy()
                    put_iv_model = put_iv_bsm.copy()
                else:
                    model_iv_array = [
                        model_cache['sabr'].sabr_vol(F=forward, K=K, T=T,
                                                     alpha=model_cache['sabr'].alpha,
                                                     rho=model_cache['sabr'].rho,
                                                     nu=model_cache['sabr'].nu)
                        for K in strikes
                    ]
                    for i, K in enumerate(strikes):
                        iv = model_iv_array[i]
                        if not np.isnan(iv) and 0.01 < iv < 3.0:
                            call_iv_model[K] = put_iv_model[K] = iv
            else:
                call_iv_model = call_iv_bsm.copy()
                put_iv_model = put_iv_bsm.copy()

        elif model_name == "Heston":
            heston_calibrator = model_cache['heston']
            calibration_results = heston_calibrator.calibrate(df, spot, r=RISK_FREE_RATE, dividend=DIVIDEND_YIELD)
            logging.debug(f"Heston calibration results for {selected_expiry}: {calibration_results}")
            expiry_result = calibration_results.get(selected_expiry, {})
            params = expiry_result.get('params', None)
            if params is None:
                logging.warning(f"Heston calibration failed for {selected_expiry}, falling back to BSM IVs")
                call_iv_model = call_iv_bsm.copy()
                put_iv_model = put_iv_bsm.copy()
            else:
                kappa, theta, sigma, rho, v0 = params
                for K in strikes:
                    try:
                        price_call = heston_calibrator.heston_price(spot, K, T, kappa, theta, sigma, rho, v0, r=RISK_FREE_RATE, dividend=DIVIDEND_YIELD)
                        price_put = heston_calibrator.heston_price(spot, K, T, kappa, theta, sigma, rho, v0, r=RISK_FREE_RATE, dividend=DIVIDEND_YIELD, option_type="put")
                        call_iv_model[K] = black_scholes_iv(spot, K, T, price_call, RISK_FREE_RATE, DIVIDEND_YIELD, "call")
                        put_iv_model[K] = black_scholes_iv(spot, K, T, price_put, RISK_FREE_RATE, DIVIDEND_YIELD, "put")
                    except Exception as e:
                        logging.debug(f"Heston IV calc failed for strike {K}: {e}")
                        call_iv_model[K] = call_iv_bsm.get(K)
                        put_iv_model[K] = put_iv_bsm.get(K)
        else:
            call_iv_model = call_iv_bsm.copy()
            put_iv_model = put_iv_bsm.copy()

        # Forward IV adjustment
        title_suffix = ""
        if view_mode == "forward" and forward_trigger > 0 and forward_minutes and forward_minutes > 0:
            T_forward = max(T - (forward_minutes / (365 * 24 * 60)), MIN_T_DAYS / 365.0)
            if T_forward < T:
                for K in strikes:
                    if K in call_iv_model:
                        try:
                            current_price = bs_price(spot, K, T, call_iv_model[K], RISK_FREE_RATE, DIVIDEND_YIELD, "call")
                            forward_iv = black_scholes_iv(spot, K, T_forward, current_price, RISK_FREE_RATE, DIVIDEND_YIELD, "call")
                            if not np.isnan(forward_iv) and 0.01 < forward_iv < 5.0:
                                call_iv_model[K] = forward_iv
                        except:
                            pass
                    if K in put_iv_model:
                        try:
                            current_price = bs_price(spot, K, T, put_iv_model[K], RISK_FREE_RATE, DIVIDEND_YIELD, "put")
                            forward_iv = black_scholes_iv(spot, K, T_forward, current_price, RISK_FREE_RATE, DIVIDEND_YIELD, "put")
                            if not np.isnan(forward_iv) and 0.01 < forward_iv < 5.0:
                                put_iv_model[K] = forward_iv
                        except:
                            pass
                title_suffix = f" (Forward +{forward_minutes}min)"

        # Prepare table data
        table = []
        for K in strikes:
            table.append({
                "strike": int(K),
                "call_price": call_price_map.get(K),
                "call_iv_bsm": call_iv_bsm.get(K),
                "call_iv_model": call_iv_model.get(K),
                "put_price": put_price_map.get(K),
                "put_iv_bsm": put_iv_bsm.get(K),
                "put_iv_model": put_iv_model.get(K),
                "volume": vol_map.get(K, 0),
                "price_quality": quality_map.get(K, 'none')
            })

        # Prepare figure
        fig = {
            "data": [
                {"x": strikes, "y": [call_iv_model.get(K) for K in strikes], "type": "scatter", "mode": "lines+markers",
                 "name": f"Call IV ({model_name})", "line": {"color": "blue", "width": 2}},
                {"x": strikes, "y": [put_iv_model.get(K) for K in strikes], "type": "scatter", "mode": "lines+markers",
                 "name": f"Put IV ({model_name})", "line": {"color": "red", "width": 2}},
                {"x": strikes, "y": [call_iv_bsm.get(K) for K in strikes], "type": "scatter", "mode": "markers",
                 "name": "Call IV (BSM)", "marker": {"color": "lightblue", "size": 8, "symbol": "circle-open"}},
                {"x": strikes, "y": [put_iv_bsm.get(K) for K in strikes], "type": "scatter", "mode": "markers",
                 "name": "Put IV (BSM)", "marker": {"color": "lightcoral", "size": 8, "symbol": "square-open"}}
            ],
            "layout": {
                "title": f"IV Smile - {model_name}{title_suffix} | Expiry: {selected_expiry.strftime('%d-%b-%Y')} | Spot: {spot:.2f}",
                "xaxis": {"title": "Strike Price"},
                "yaxis": {"title": "Implied Volatility"},
                "hovermode": "x unified",
                "template": "plotly_white",
                "height": 520,
                "showlegend": True
            }
        }

        status_msg = f"Strikes: {len(strikes)} | Spot: {spot:.2f} | DTE: {days_to_exp} days"
        if view_mode == "forward" and title_suffix:
            status_msg += f" | Forward T: {T_forward:.4f} (from {T:.4f})"

        return fig, table, status_msg

    except Exception as e:
        logging.error(f"update_iv failed: {e}", exc_info=True)
        return {"data": [], "layout": {"title": "Error loading data"}}, [], f"Error: {str(e)}"


if __name__ == "__main__":
    logging.info("Starting IV dashboard on http://0.0.0.0:8053")
    app.run(host="0.0.0.0", port=8053, debug=True)
