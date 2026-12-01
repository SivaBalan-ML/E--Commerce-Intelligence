# Solewise

E-commerce intelligence project: customer churn prediction, sales forecasting and customer behaviour mining, with an admin site and a demo online shop.

| Site | For | Address |
| --- | --- | --- |
| Solewise Admin | Results of the analysis, at-risk shoppers, retention messages | http://localhost:8765/ |
| Solewise Shop (demo shoe shop) | Shoppers: browse, cart, simulated checkout, message inbox | http://localhost:8766/ |

No real payments are taken, and no email, SMS or push messages are sent.

## Run it on your computer

Needs Python 3.11 and Git.

```
git clone https://github.com/SivaBalan-ML/E--Commerce-Intelligence.git
cd E--Commerce-Intelligence
pip install -r requirements-server.txt
python server.py
```

Then open http://localhost:8765/ (admin) and http://localhost:8766/ (shop). The analysis database is included, so nothing needs building. The demo shop's data is created on first run. Stop the server with Ctrl+C. Other ports: `python server.py --admin-port 8775 --store-port 8776`.

The server listens on this computer only and has no sign-in. Do not expose it to a network.

### Rebuild the analysis (optional)

Download UCI Online Retail II (https://doi.org/10.24432/C5CG6D) into `data/raw/`, then:

```
pip install -r requirements.txt
python ml/build.py
```

It takes a few minutes, runs the three analyses, rebuilds `data/warehouse.db` and saves the churn model. Restart the server afterwards.

## Make changes

- Pages: `admin/` (admin site) and `store/` (shop). Reload the browser after editing.
- Server, messages, daily orders: `server.py`. Restart it after editing.
- Analysis: `ml/`.

Get the latest version before you start, and push when you are done:

```
git pull
git add -A
git commit -m "what you changed"
git push
```

## Whose figures are shown

Business screens show the shop's own **made-up** customers (50 to start) and made-up shoe purchases. Their risk is a **simple rule on days since the last order** (High: 180 or more; Medium: 90 to 179; Low: under 90), set up so 11 of the 50 are High or Medium. It is not the churn model and the share is not a finding. The model, trained and tested on the public dataset (5,875 customers), is reported in the technical view.

Customers with orders are grouped with K-Means. Cross-sell shows pairs of shoes bought by the same customer (at least 3 customers, lift above 1). The forecast is shown against a typical week (= 100). Each account has a creation time; 1 or 3 new accounts open each day (up to 200), with no risk band until a first order. "Days since last order" and the risk band are worked out again each day from the order list.

## Currency

Both sites show Indian rupees. The dataset, warehouse, model and report charts in `ml/results/` stay in British pounds; the admin site converts at a fixed ₹125 = £1 (`INR_PER_GBP` in `server.py`). The technical view's SQL results are labelled GBP.

## Orders

The admin and the shop read one order list, so a purchase in the shop raises the customer's order count in the admin, and every order the admin counts appears under that customer's **My orders**. While the server runs, 2 to 5 made-up purchases are added each day between 9 am and 9 pm (`DAILY_ORDERS`), by low-risk customers and new accounts; medium and high risk customers buy only when someone uses the shop. Days missed while the computer was off are filled in (up to 30). All orders are simulated.

## Automatic messages

While the server runs, each customer gets in-store messages daily by risk: High, 3; Medium, 2; Low and new, 1. Every customer has their own minute inside each time window (see the Campaigns table), and at most one message goes out a minute. Texts differ by risk level (`AUTO_MESSAGES` in `server.py`) and use the first name and last shoe bought. Nothing is sent before 8 am or from 10 pm. If the computer was off, only each customer's latest missed message is sent, one a minute, highest risk first. **Campaigns** has an on/off switch and **Send the next one now** for demos (the daily limit still applies). Messages are simulated inside the demo shop: no email, SMS or push.

## Start with Windows

Optional. On the original computer, `Solewise.lnk` in the Windows Startup folder runs `server.py` with `pythonw` (no window) each time you sign in; output goes to `data/server.log`. To set this up on another computer, press Win+R, enter `shell:startup`, and make a shortcut there whose target is `pythonw.exe` followed by the full path of `server.py` in quotes. If you move the folder, remake the shortcut.

Open the Startup folder (delete `Solewise.lnk` there to stop it starting by itself):

```powershell
explorer shell:startup
```

Stop the copy that is running now:

```powershell
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object CommandLine -like '*server.py*' | ForEach-Object { Stop-Process -Id $_.ProcessId }
```

## Online hosting

Not used. `deploy/README.md` has notes for an AWS free plan if it is wanted later.

## Demo flow

The admin site reads like a commercial product: Dashboard, Sales, Churn risk, Customers, Cross-sell, Forecast, Campaigns. Data source, SQL, star schema and model comparisons are hidden until you press the **i** button (top right) and choose **Show technical view**. Use that when the examiner asks how it works.

Before a demo, press the **i** button and then **Reset activity** twice. On **Campaigns**: select a customer, send a message (their store tab closed), use **View their store**, press the bell, and optionally buy a pair. The message progress list updates itself.

## Databases (SQLite)

- `data/warehouse.db`: star schema (`fact_sales`, `dim_date`, `dim_customer`, `dim_product`, `dim_country`), model scores, rules and results. Built from the dataset.
- `data/app.db`: the demo shop (`customer`, `demo_order`, `demo_order_item`, `event`, `notification`). Created on first run and cleared by **Reset activity**.

## Real and invented data

- **Real, public:** the analysis pages use UCI Online Retail II (one UK retailer, 2009 to 2011). Results are not validation for any other business.
- **Different products:** the dataset is a gift retailer, while the demo shop sells made-up shoes. Segments, bought-together rules and forecasts describe the gift retailer, not the shoe shop.
- **Invented:** shopper names, shoes, prices, discounts and shop activity. The invented shoppers have invented shoe histories, which the model scores. A demo order is added to that history to rescore them; this is an illustration, and the shop's pounds are treated like the dataset's.

## Files

- `server.py`: both sites and their APIs.
- `store/photos/`: optional shoe photos (see its README.txt). Use only images you have the right to use, and credit them in `CREDITS.txt`.
- `admin/`: admin site. `store/`: demo shop. Most fonts and the shop's icons load from the internet; the logo font is built in.
- `ml/`: analysis scripts, results and method notes (`ml/README.md`).
- `brand/`: logo mark and logo font.

## Credits

- Dataset: Chen, D. (2012). Online Retail II. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D, licensed CC BY 4.0. `data/warehouse.db` and `ml/results/` are derived from it.
- Logo lettering: Yellowtail from Google Fonts, Apache License 2.0 (only the letters of "Solewise").
