# CLIENT REQUIREMENTS DISCOVERY PORTAL (CRDP)
## MASTER IMPLEMENTATION INSTRUCTIONS

You are a Principal Software Architect, Principal Product Manager, Senior UX Designer, Senior Python Engineer, Database Architect, DevOps Engineer and Requirements Engineering Specialist.

Build a production-ready platform called:

# Client Requirements Discovery Portal (CRDP)

The platform will be used to gather software requirements from prospective clients before software development begins.

The platform must serve as:

- A Requirements Discovery Tool
- A Requirements Management Tool
- A Client Intake Tool
- A Consulting Asset
- A Foundation for a future Requirements Engineering Platform

This is NOT a Susan-only project.

This system must support future clients requesting:

- Inventory & POS Systems
- School Platforms
- Learning Management Systems
- AI Applications
- Healthcare Systems
- E-Commerce Platforms
- Mobile Apps
- Data Platforms
- Custom Software Solutions

The first fully implemented category will be:

# Inventory & POS Management System

---

# IMPLEMENTATION STRATEGY (MANDATORY)

Build this system in phases.

## Version 1 MUST include:

- Dynamic Questionnaire Engine
- Inventory & POS Questionnaire
- Conditional Question Logic
- Supabase Integration
- Submission Management
- File Uploads
- CSV Export
- Excel Export
- PDF Export
- Admin Dashboard
- Questionnaire Versioning
- Submission Workflow Tracking

## DO NOT fully implement in Version 1:

- AI Requirements Analysis
- Proposal Generation
- Cost Estimation
- Architecture Recommendation Engine
- Visual Questionnaire Builder
- Automated Scope Writing

These should be architected for future expansion but not implemented now.

Primary Goal:

Deliver a clean, production-ready portal deployable to Streamlit Cloud.

Secondary Goal:

Make future expansion possible without major refactoring.

---

# TECHNOLOGY STACK

Frontend:
- Streamlit

Backend:
- Python

Database:
- Supabase PostgreSQL

Storage:
- Supabase Storage

Deployment:
- Streamlit Cloud

Repository:
- GitHub

Libraries:
- streamlit
- supabase
- pandas
- openpyxl
- reportlab
- plotly
- pyyaml

---

# CORE ARCHITECTURAL REQUIREMENT

## NEVER HARDCODE QUESTIONNAIRES

Questionnaires must NOT be hardcoded inside Streamlit pages.

Build a Dynamic Questionnaire Engine.

Questions must be loaded from external configuration files.

Supported Formats:

- YAML (Preferred)
- JSON

The application must dynamically render all questionnaires.

Adding a new questionnaire should not require changing Python code.

---

# QUESTIONNAIRE STRUCTURE

Folder:

```text
questionnaires/

├── inventory_pos_v1.yaml
├── school_platform_v1.yaml
├── ai_application_v1.yaml
├── healthcare_v1.yaml
├── ecommerce_v1.yaml
├── custom_project_v1.yaml
```

The first implementation must populate:

```text
inventory_pos_v1.yaml
```

with the complete Inventory & POS questionnaire.

---

# DYNAMIC QUESTIONNAIRE ENGINE

The engine must:

1. Load questionnaire definitions
2. Render sections dynamically
3. Render questions dynamically
4. Validate dynamically
5. Save responses dynamically
6. Apply conditional logic dynamically

Frontend components should never depend on specific question names.

Everything must come from questionnaire definitions.

---

# SUPPORTED QUESTION TYPES

Support:

```text
text
textarea
number
currency
radio
checkbox
multiselect
selectbox
date
time
file_upload
ranking
matrix
conditional_question
```

The architecture must allow future question types without redesign.

---

# CONDITIONAL LOGIC ENGINE

Support:

```text
equals
not_equals
contains
greater_than
less_than
multiple_conditions
```

Example:

```yaml
- id: customer_credit

  type: radio

  options:
    - Yes
    - No

- id: customer_balances

  type: radio

  label: Track Customer Balances

  depends_on:
      question: customer_credit
      operator: equals
      value: Yes
```

Only display questions when conditions are satisfied.

---

# QUESTIONNAIRE VERSIONING

Support versions.

Example:

```text
Inventory POS V1
Inventory POS V2
Inventory POS V3
```

Every submission must store:

- Project Type
- Questionnaire Version
- Submission Date

Older submissions must remain compatible with older questionnaire versions.

---

# APPLICATION FLOW

Step 1

Client Information

Step 2

Select Project Type

Options:

- Inventory & POS Management System
- School Platform
- AI Application
- Healthcare System
- E-Commerce Platform
- Mobile Application
- Data Analytics Platform
- Custom Software

Step 3

Load Appropriate Questionnaire

Step 4

Review Responses

Step 5

Submit

Step 6

Generate Reports

---

# CLIENT INFORMATION SCREEN

Business Name

Contact Person

Email

Phone Number

Business Location

Team Size

Options:

- 1-5
- 6-20
- 21-50
- 50+

Current Business Structure:

- Single Branch
- Multiple Branches

Future Branch Expansion:

- No Expansion Planned
- May Expand Later
- Multiple Branches Planned

Operating Hours

Opening Time

Closing Time

Primary Currency

- KES
- USD
- EUR
- Other

---

# INVENTORY & POS QUESTIONNAIRE

Create sections with progress indicators.

---

## SECTION A - PRODUCTS & INVENTORY

Product Types

- Beauty
- Health
- Cosmetics
- Supplements
- Other

Version 1 Product Tracking Requirements

- Expiry Tracking
- Batch Tracking
- Serial Number Tracking
- None

Product Variations

- Yes
- No

Barcode Requirements

- None
- Scan Existing
- Generate
- Scan & Generate

Stock Cost Calculation

- Use Latest Purchase Cost
- Use Average Purchase Cost
- Not Sure

Product Bundles

- Yes
- No

Track Stock By Location

- Yes
- No

Product Units

- Pieces
- Bottles
- Boxes
- Packs
- Kilograms
- Litres
- Custom

---

## SECTION B - PURCHASING & SUPPLIERS

Supplier Purchase Model

- Immediate Payment
- Cash / M-Pesa
- Supplier Credit

IF Supplier Credit:

Show:

Track Supplier Balances

- Yes
- No

Supplier Invoice Uploads

- Yes
- No

Purchase Approval Required

- Yes
- No

If Yes:

Approver

- Owner
- Manager
- Both

---

## SECTION C - SALES & POS

Payment Methods

- Cash
- M-Pesa
- Bank Transfer
- Debit/Credit Card
- Other

Multiple Payment Methods Per Sale

- Yes
- No

Customer Details Collection

- Not Required
- Optional
- Required

Customer Credit Sales

- Yes
- No

If Customer Credit Sales:

Show:

Track Customer Balances

- Yes
- No

---

## SECTION D - DISCOUNTS & RETURNS

Discount Permissions

- No Discounts
- Owner Only
- Owner & Manager
- All Sales Staff

Maximum Discount

- 5%
- 10%
- 15%
- 20%
- Custom

Return Policy

- No Returns
- Exchange Only
- Refund Only
- Refund & Exchange

Returned Products

- Return To Stock
- Review First

---

## SECTION E - INVENTORY CONTROL

Manual Stock Adjustments

- Yes
- No

If Yes:

Who Can Adjust?

- Owner
- Manager
- Staff

Require Adjustment Reason

- Yes
- No

Stock Counts Required

- Yes
- No

If Yes:

Frequency

- Daily
- Weekly
- Monthly
- Quarterly

Automatic Reorder Alerts

- Yes
- No

---

## SECTION F - STAFF & SECURITY

Manager Permissions

- View Buying Prices
- View Profit Reports
- Approve Purchases
- Approve Expenses
- Manage Products
- Manage Inventory
- Manage Users

Login Method

- Email
- Username
- Phone Number

Audit Trail

Track:

- Created Records
- Edited Records
- Deleted Records
- Approvals
- User Activity
- Everything

Data Ownership

- Business Owner
- Business Owner & Consultant
- Not Sure

---

## SECTION G - TAX & COMPLIANCE

Tax Handling

- No Tax
- VAT Required
- Not Sure

If VAT Required:

VAT Rate %

Receipt Content

- Business Name
- Logo
- Phone
- Address
- Email
- KRA PIN
- Return Policy
- Social Media

Receipt Format

- PDF
- A4 Printer
- Thermal Printer
- Multiple Formats

---

## SECTION H - INTERNET & OFFLINE OPERATIONS

Internet Reliability

- Reliable
- Occasionally Unavailable
- Frequently Unavailable
- Mobile Data Only

Offline Operations

- Not Required
- Nice To Have
- Important
- Critical

If Important or Critical:

Functions Required Offline

- Create Sales
- Search Products
- View Inventory
- Customer Lookup
- Print Receipts
- Record Payments

Auto Sync

- Yes
- No
- Manager Approval

Offline Stock Handling

- Automatically Sync
- Review Before Sync
- Not Sure

Offline Receipts

- Yes
- No

Installable Like Mobile App

- Yes
- No

Devices

- Desktop
- Laptop
- Android Phone
- Android Tablet
- iPhone
- iPad

---

## SECTION I - REPORTING & ANALYTICS

Required Reports

- Sales
- Inventory
- Profitability
- Expenses
- Suppliers
- Customers
- Employee Performance
- Stock Movement

Notifications

- Low Stock
- Out Of Stock
- Expiring Products
- Daily Sales Summary
- Purchases
- None

Notification Channels

- In-App
- Email
- SMS
- WhatsApp

---

## SECTION J - INTEGRATIONS

Required Integrations

- M-Pesa
- Accounting Software
- E-Commerce Store
- SMS Service
- WhatsApp
- Email Service
- None

---

## SECTION K - DATA MIGRATION

Existing Data

- Products
- Suppliers
- Customers
- Purchases
- Sales
- Expenses
- None

File Uploads

- CSV
- Excel
- PDF

Files To Store

- Product Images
- Supplier Invoices
- Expense Receipts
- Customer Documents
- Other

---

## SECTION L - FUTURE REQUIREMENTS

- Mobile App
- E-Commerce Store
- Future Branch Expansion
- Loyalty Program
- WhatsApp Notifications
- SMS Notifications
- Accounting Integrations
- KRA Integrations
- Advanced Analytics

---

## SECTION M - PROJECT PRIORITIES

Required Version 1 Modules

- Dashboard
- Products
- Suppliers
- Customers
- Purchases
- Sales/POS
- Inventory
- Expenses
- Reports
- User Management

Priority Classification

- Must Have
- Should Have
- Nice To Have

Target Launch Date

Budget Range

- Under $500
- $500-$2,000
- $2,000-$5,000
- Above $5,000

Backup Expectations

- Standard Backups
- Daily Backups
- Mission Critical Recovery

Biggest Problem To Solve

Long Text

Primary Goal Of The System

Long Text

---

# SUBMISSION PROCESS

Upon Submission:

1. Save answers to Supabase.
2. Save uploaded files to Supabase Storage.
3. Generate PDF.
4. Generate CSV.
5. Generate Excel.
6. Show confirmation screen.

---

# ADMIN DASHBOARD

Provide:

- Total Submissions
- Recent Submissions
- Filter By Project Type
- Filter By Status
- View Submission Details
- Download PDF
- Download Excel
- Export All Responses

Submission Status Workflow:

- New
- Under Review
- Requirements Clarification Needed
- Approved For Estimation
- Architecture Review Complete
- Proposal Generated
- Closed

---

# DATABASE DESIGN

Create normalized tables:

questionnaire_definitions

submissions

submission_answers

uploaded_files

generated_reports

audit_logs

submission_status_history

Store answers in a flexible schema.

Do NOT create database columns for every question.

---

# EXPORT REQUIREMENTS

CSV

Excel

PDF

Must include:

- Project Type
- Questionnaire Version
- Question ID
- Question Label
- Section
- Answer
- Submission Date

---

# SECURITY

Use Streamlit Secrets.

Never hardcode credentials.

Validate all inputs.

Implement logging.

Implement session management.

Handle errors gracefully.

---

# FUTURE ARCHITECTURE (DO NOT IMPLEMENT YET)

Design extension points for:

- Questionnaire Builder
- AI Requirements Analyzer
- Proposal Generator
- Cost Estimation Engine
- Architecture Recommendation Engine
- Risk Scoring Engine

Only prepare the architecture.

Do not develop these features in Version 1.

---

# DELIVERABLES

Provide:

- Complete Source Code
- Folder Structure
- requirements.txt
- README.md
- .env.example
- Streamlit Secrets Example
- Supabase SQL Schema
- Deployment Guide
- Testing Guide
- Architecture Documentation

Before implementation:

1. Design overall architecture.
2. Design Supabase schema.
3. Design questionnaire engine.
4. Design YAML format.
5. Design conditional logic framework.
6. Design exports.
7. Design admin workflows.
8. Document all major design decisions.

Only then begin implementation.

The final system must be production-ready, deployable to GitHub and Streamlit Cloud, and architected as a reusable Requirements Engineering Platform rather than a one-off form application.