# EduPath analytics (Streamlit)

A staff-only analytics app that sits beside the web app. It does **not** touch the database: it signs in through
the EduPath REST API, so every figure is already scoped to the signed-in role (super admin: platform;
university admin: own university; reviewer: review work; organization: own opportunities). Students are refused.

```bash
pip install -r streamlit_app/requirements.txt
export EDUPATH_API_URL=http://localhost:5000      # where the Flask app is running
streamlit run streamlit_app/app.py
```

* **Overview** – role-specific KPIs and charts from `/api/v1/analytics/overview`.
* **Reports** – the same server-scoped reports as the web app (`/api/v1/reports`), with date range, in-view
  search/filter, and CSV / Excel download (the files come straight from the API, including its formula-injection
  protection and `X-Report-Truncated` signal).
* Tracked applications are always shown as *self-reported* counts. EduPath does not submit or verify applications.
* The password is used for one login request and is not stored; the session cookie lives in the Streamlit session.
* In production run it behind HTTPS (the API sets Secure cookies) and point `EDUPATH_API_URL` at the HTTPS origin.
