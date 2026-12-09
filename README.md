# ✈️ TripWise – AI-Powered Travel Planner

<p align="center">
  <b>Travel Smarter. Explore Better. Plan Effortlessly.</b>
</p>

<p align="center">
  <a href="https://tripwise-zeta-smoky.vercel.app/">
    <img src="https://img.shields.io/badge/Live%20Demo-Visit%20TripWise-00B894?style=for-the-badge&logo=vercel&logoColor=white" />
  </a>
  <img src="https://img.shields.io/badge/IBM-watsonx%20Orchestrate-0F62FE?style=for-the-badge&logo=ibm&logoColor=white" />
  <img src="https://img.shields.io/badge/Internship-IBM%20%26%20Edunet-orange?style=for-the-badge" />
</p>

## 🌐 Live Application

**Try TripWise here:**

👉 https://tripwise-zeta-smoky.vercel.app/

---

## 📌 Project Overview

TripWise is an AI-powered travel planning web application designed to simplify the process of discovering destinations and creating personalized travel itineraries.

The application uses **IBM watsonx Orchestrate** to generate intelligent travel itineraries based on user preferences, including destination, travel duration, budget, number of travellers, companion type and interests.

TripWise combines AI-powered recommendations with a structured attraction dataset and Python-based calculations to provide a convenient travel planning experience.

## 🎓 Internship Information

This project was developed as part of the **IBM Virtual Internship in association with Edunet Foundation**.

- **Organization:** IBM
- **Internship Partner:** Edunet Foundation
- **Project:** TripWise – Travel Planner Agent
- **Problem Statement:** AI-powered Travel Planner Agent
- **AI Platform:** IBM watsonx Orchestrate

The project demonstrates the practical application of IBM AI technologies in building an intelligent travel planning solution.

## ✨ Key Features

### 🤖 AI-Powered Itinerary Generation
- Uses IBM watsonx Orchestrate.
- Generates personalized multi-day travel itineraries.
- Considers destination, interests, budget and companion type.
- Distributes attractions across the selected travel dates.
- Prevents duplicate attractions across the itinerary.
- Includes a rule-based fallback when AI generation is unavailable.

### 🔍 Explore Destinations
- Browse attractions from the master Excel dataset.
- Search attractions by name and destination.
- Filter attractions by category.
- Discover beaches, nature spots, historical places, temples, museums and adventure destinations.

### ❤️ Saved Places
- Save favourite attractions.
- View all saved destinations in one place.
- Remove saved attractions.
- Add saved places to an itinerary.

### 🗓️ Smart Itinerary Management
- Generate multi-day travel plans.
- Add attractions to individual days.
- Remove attractions from itineraries.
- Track scheduled visiting durations.
- Prevent accidental duplicate additions.

### 💰 Budget Management
- Calculate attraction entry costs per person.
- Calculate total group entry expenses.
- Display remaining budget.
- Automatically recalculate expenses when attractions are added or removed.

*Note: The current budget calculation focuses on attraction entry fees. Food, transportation and accommodation expenses are not included.*

### 👤 Profile and Settings
- Editable user profile.
- Travel statistics.
- Default traveller preferences.
- Preferred travel categories.
- Light and dark themes.
- Currency display preferences.
- Notification preference controls.

Profile, settings and saved places are persisted using browser localStorage. Full user authentication and cloud-based profile synchronization are not currently implemented.

---

## 🛠️ Technology Stack

| Component | Technologies |
|---|---|
| Frontend | HTML5, CSS3, JavaScript |
| Backend | Python, Flask |
| AI Integration | IBM watsonx Orchestrate |
| Authentication | IBM Cloud IAM |
| Dataset | Microsoft Excel, Pandas, OpenPyXL |
| API Communication | REST APIs, Requests |
| Client-side Storage | localStorage |
| Version Control | Git, GitHub |
| Deployment | Vercel |

## 🧠 System Architecture

```text
              USER
               |
               v
       TRIPWISE WEB APP
       HTML / CSS / JS
               |
               v
         FLASK BACKEND
               |
       +-------+--------+
       |                |
       v                v
 IBM watsonx       MASTER EXCEL
 ORCHESTRATE       ATTRACTION DATA
       |                |
       v                |
 AI ITINERARY           |
 GENERATION             |
       |                |
       +-------+--------+
               |
               v
       PYTHON VALIDATION
       AND CALCULATIONS
               |
               v
       PERSONALIZED
       TRAVEL ITINERARY
               |
               v
             USER
```

## 📂 Project Structure

```text
TripWise/
│
├── api/
│   └── index.py
│
├── backend/
│   ├── app.py
│   ├── config.py
│   ├── database_service.py
│   │
│   ├── data/
│   │   └── tripwise_master_attractions.xlsx
│   │
│   ├── services/
│   │   ├── orchestrate_service.py
│   │   ├── itinerary_service.py
│   │   └── granite_service.py
│   │
│   ├── static/
│   │   ├── css/
│   │   └── js/
│   │
│   └── templates/
│       └── index.html
│
├── requirements.txt
├── vercel.json
├── .env.example
├── .gitignore
└── README.md
```

## ⚙️ Local Installation and Setup

### 1. Clone the Repository

```bash
git clone https://github.com/sharandm27-eng/TripWise.git
```

### 2. Navigate to the Project

```bash
cd TripWise
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it on Windows:

```bash
venv\Scripts\activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure Environment Variables

Create a `.env` file inside the `backend/` directory.

Add your IBM watsonx Orchestrate configuration:

```env
ORCHESTRATE_API_KEY=your_ibm_api_key
ORCHESTRATE_URL=your_orchestrate_instance_url
ORCHESTRATE_AGENT_ID=your_agent_id
ORCHESTRATE_TIMEOUT=60
```

Replace the placeholders with your actual IBM Cloud credentials.

**Never upload your `.env` file or API keys to GitHub.**

### 6. Run the Application

Navigate to the backend directory:

```bash
cd backend
```

Start Flask:

```bash
python app.py
```

Open your browser:

```text
http://127.0.0.1:5000
```

---

## ☁️ Deployment

TripWise is deployed using **Vercel**.

Live URL:

https://tripwise-zeta-smoky.vercel.app/

The deployment uses:
- Vercel Python serverless runtime.
- Flask application entry point through `api/index.py`.
- Routing configuration through `vercel.json`.
- Vercel Environment Variables for IBM credentials.

## 🔐 Security

- IBM API credentials are stored in environment variables.
- `.env` files are excluded using `.gitignore`.
- Sensitive credentials are not exposed in frontend JavaScript.
- IBM Cloud IAM is used for authentication with IBM services.

## 🚀 Future Enhancements

- Real-time weather integration.
- Interactive maps and route optimization.
- Transport and accommodation recommendations.
- Travel expense estimation including food and transportation.
- User authentication and cloud-based profile storage.
- Collaborative trip planning.
- Booking integration.

## 🎯 Project Objective

The objective of TripWise is to demonstrate how AI-powered automation can simplify travel planning by combining intelligent itinerary generation, structured destination data and interactive web technologies.

## 👨‍💻 Developed As Part Of

**IBM Virtual Internship – Edunet Foundation**

This project represents the practical implementation of AI and cloud technologies through the IBM internship program.

---

<p align="center">
  <b>TripWise – Travel Smarter, Explore More! ✈️</b>
</p>

<p align="center">
  Developed with ❤️ as part of the IBM & Edunet Foundation Virtual Internship.
</p>

<p align="center">
  <a href="https://github.com/sharandm27-eng/TripWise">GitHub Repository</a>
  •
  <a href="https://tripwise-zeta-smoky.vercel.app/">Live Demo</a>
</p>
