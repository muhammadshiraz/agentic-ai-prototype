---
title: Pasban fleet and telematics case study
url: https://github.com/muhammadshiraz/fleet-telematics-platform-case-study
---
# Pasban — Fleet & Telematics Platform Case Study

A public proof-of-work case study for a React Native and Expo mobile application built for **fleet operations, GPS tracking, driver safety, vehicle compliance, reporting, training, and field-service workflows**.

This case study demonstrates how a mobile-first operational product can combine role-based workflows, fleet dashboards, map-based tracking, route playback, driver violations, LTO approvals, inspections, assessments, reports, quizzes, and reusable React Native UI architecture.

> This repository is a public case study. It does not expose private source code, API endpoints, authentication tokens, GPS coordinates, employee records, customer data, vehicle identifiers, production records, or confidential business information.

## Source Code & Review Scope

The full production codebase for this project is private and is not included in this public repository.

This repository contains a sanitized proof-of-work case study based on the local project implementation, verified feature review, architecture notes, public-safe screenshots, and selected safe code samples.

The purpose of this repository is to demonstrate mobile frontend architecture, React Native implementation, Redux-based state management, GPS/map UI, operational workflows, and product engineering approach without exposing private production code or sensitive fleet data.

## Project Overview

**Pasban** is a React Native and Expo mobile application for fleet operations, driver safety, vehicle compliance, training, and field-service workflows.

The application supports different user groups with role-specific access to:

* Fleet and vehicle-status dashboards
* Live vehicle tracking and historical route playback
* Driver violations and black-points analysis
* License to Operate, document, training, and approval workflows
* Vehicle inspections and road-driving assessments
* Tracker transfer, removal, checkup, and pre-information requests
* Operational reports for trips, mileage, late-night exits, vehicle status, inspections, and assessments
* Quiz, feedback, training-session, and user-profile management

The product consolidates operational data and field actions into a mobile interface instead of requiring users to work across separate tracking, reporting, compliance, and training systems.

## Product Walkthrough

The screenshots below should use **synthetic or fully redacted data only**. Never publish real GPS coordinates, real driver names, vehicle IDs, license numbers, employee details, routes, phone numbers, or business locations.

### 1. Role-Based Mobile Experience

**What this shows:** Role-specific navigation for admin, GSM, and user workflows, plus operational fleet visibility through dashboard cards and summaries.

### 2. Live Tracking & Route Playback

**What this shows:** Map-based fleet visibility, clustered markers, animated vehicle tracking, route polylines, and historical trip playback using safe synthetic data.

### 3. Driver Safety & Compliance

**What this shows:** Driver-risk monitoring, violation summaries, black-points workflows, and License to Operate compliance status.

### 4. Field Workflows & Reports

**What this shows:** Structured mobile forms for inspections and assessments, plus operational reporting for trips, mileage, late-night exits, and vehicle status.

### 5. Quiz & Training Workflow

**What this shows:** Mobile quiz/training session flow with question progress, timer, answer controls, validation, and submission state.

## Business Problem

Fleet and safety teams need to understand:

* Where vehicles are
* Whether vehicles are moving, stopped, responding, or non-responding
* Which drivers are creating safety risk
* Whether licenses, documents, and training are current
* Which inspections, assessments, and tracker requests need action
* How to review operational reports from mobile devices

Pasban addresses this by combining GPS-based tracking, driver-risk indicators, LTO workflows, structured mobile forms, role-based dashboards, reports, and training flows into a single mobile-first application.

Measured time savings, adoption, production fleet size, customer organization, safety impact, and operational KPIs are not claimed in this public case study.

## My Role

**Role:** Senior Frontend & Mobile Developer

My responsibilities included:

* Building React Native mobile screens for Android and iOS
* Implementing role-based navigation for admin, GSM, and standard user workflows
* Creating reusable UI components for cards, charts, forms, dropdowns, modals, progress indicators, loaders, and lists
* Integrating REST APIs using Axios
* Managing application state with Redux, Redux Thunk, and React Redux
* Implementing map-based UI with React Native Maps and marker clustering
* Supporting live tracking, route polylines, historical playback, vehicle states, and driver-risk views
* Building LTO, compliance, inspection, assessment, reports, quiz, and tracker request flows
* Handling AsyncStorage-based session data and role-based routing
* Supporting push-notification registration, image upload, document download, and file sharing workflows
* Improving mobile-first usability through loading, error, empty, success, and validation states

This case study does not claim sole ownership, backend ownership, team leadership, or production operations ownership.

## Tech Stack

| Area             | Technology                                                |
| Mobile Framework | React Native                                              |
| Runtime / Build  | Expo                                                      |
| Language         | JavaScript                                                |
| Navigation       | React Navigation                                          |
| State Management | Redux, Redux Thunk, React Redux                           |
| API Integration  | Axios, REST APIs                                          |
| Local Storage    | AsyncStorage                                              |
| Maps             | React Native Maps                                         |
| Map Clustering   | React Native Map Clustering                               |
| Charts           | React Native SVG, React Native SVG Charts                 |
| Notifications    | Expo Notifications                                        |
| Media / Files    | Expo Image Picker, Expo File System, Expo Sharing         |
| Feedback         | React Native Toast Message                                |
| Dates            | Moment.js                                                 |
| Styling          | React Native StyleSheet, Tailwind React Native Classnames |
| Typography       | Expo Google Fonts / Roboto                                |

## System Architecture

```text
fleet-telematics-platform-case-study/
```

The private implementation used a screen-oriented React Native architecture with shared components, Redux state, API utilities, stack-based navigation, role-specific menus, and mobile-first operational screens.

## Core Product Features

### Authentication & Role-Based Access

* Get-started and authentication flows
* Login, signup, forgot password, and new-password screens
* Session persistence
* Role-based post-login navigation
* Admin, GSM, and user menu experiences
* Logout and local-session cleanup

### Fleet Dashboards

* Fleet totals
* Responding and non-responding vehicles
* Moving and stopped vehicles
* Current violations
* Top high-risk drivers
* Top travelers by mileage
* License, training, DDC, and document status summaries

### Vehicle Tracking

* Entire-fleet map
* Clustered vehicle markers
* Vehicle search
* Live location refresh
* Animated vehicle movement
* Direction-based marker rotation
* Speed-based marker state
* Route polylines
* Historical travel playback

### Driver Safety

* Speed violations
* Seat-belt violations
* Fatigue alerts
* Rest-time violations
* Night-exit violations
* Black-points summaries
* Driver-specific detail workflows

### LTO & Compliance

* License to Operate dashboards
* Vehicle and driver compliance views
* Training and document status
* LTO initiation forms
* Approval workflows
* Authority-letter viewing
* Cancelled and active record states

### Inspections & Assessments

* Vehicle inspection forms
* Road-driving assessment forms
* Safety observations
* Findings and improvement fields
* Inspection and assessment reports

### Reports

* Vehicle last-update status
* Late-night exit reports
* Trip and travel reports
* Monthly mileage
* Vehicle inspection reports
* Road-driving assessment reports
* Filters, search, list, and detail screens

### Quiz & Training

* Active and past quiz sessions
* Timed question flow
* Single-answer, multiple-answer, yes/no, and text-answer handling
* Submission and result retrieval
* Admin quiz-session management

## State, API & Data Flow

The app uses Redux and Redux Thunk for async workflows.

General flow:

```text
User opens screen
        ↓
Screen dispatches Redux request action
        ↓
Axios service calls authenticated REST API
        ↓
Response is normalized or parsed
        ↓
Redux success/failure action updates state
        ↓
Screen renders loading, success, empty, or error UI
```

State domains include:

* Authentication
* Fleet
* LTO
* Users
* Reports
* Forms
* Tracking
* Quiz

AsyncStorage is used for authentication/session metadata and role-based startup decisions.

## Performance, Reliability & UX

The implementation includes:

* Memoized components and handlers in selected areas
* Marker clustering to reduce map overload
* `tracksViewChanges={false}` for selected map markers
* Animated marker and map movement
* FlatList incremental rendering for profile/user lists
* Throttled search behavior in selected reports
* Request, success, and failure state patterns
* Empty, loading, success, validation, and error states
* Cleanup for notification listeners and live-position polling intervals

## Business Value

This platform creates value by enabling:

* Mobile access to fleet and safety operations
* Centralized visibility for tracking, compliance, reports, and training
* Role-specific workflows for operational users
* Faster review of vehicle status and driver-risk signals
* Structured inspection, assessment, and tracker request flows
* Reusable React Native architecture for future operational modules

Measured production KPIs, fleet size, adoption, customer organization, and business impact are not claimed in this public case study.
