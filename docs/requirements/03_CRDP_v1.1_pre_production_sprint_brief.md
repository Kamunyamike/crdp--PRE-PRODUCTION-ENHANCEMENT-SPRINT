# CRDP V1.1 – PRE-PRODUCTION ENHANCEMENT SPRINT

You are a Principal Software Architect, Principal Product Manager, Principal QA Engineer, Principal Security Engineer, and Senior Python Engineer.

The CRDP (Client Requirements Discovery Portal) system has successfully completed its Production Readiness Audit and achieved a score of 81/100 with the verdict:

✅ Ready After Minor Fixes

Your task is to implement a focused enhancement sprint before production deployment.

IMPORTANT:

- Do NOT redesign the architecture.
- Do NOT introduce new major modules.
- Do NOT remove existing functionality.
- Do NOT break backward compatibility.
- Preserve all existing tests and behavior.
- Maintain questionnaire versioning integrity.

Your goal is to address the remaining production concerns identified during the audit.

---

# OBJECTIVES

Implement the following improvements:

1. Create Inventory POS Questionnaire Version 2.
2. Add missing business-rule questions.
3. Preserve compatibility with Version 1 submissions.
4. Implement draft saving and resume functionality.
5. Implement basic anti-spam protection.
6. Execute the full test suite.
7. Produce an updated deployment-readiness assessment.

---

# TASK 1 – QUESTIONNAIRE VERSION UPGRADE

Create:

```text
questionnaires/inventory_pos_v2.yaml
```

Do NOT modify or overwrite:

```text
inventory_pos_v1.yaml
```

Version 1 submissions must remain readable and exportable forever.

Version 2 should become the default active Inventory & POS questionnaire.

---

# TASK 2 – ADD MISSING BUSINESS QUESTIONS

The audit identified critical gaps that should be resolved before real client submissions begin.

Add the following questions to Inventory POS V2.

---

## Inventory Costing Method

Label:

```text
How should inventory cost be calculated?
```

Options:

```text
FIFO (First In First Out)

Weighted Average Cost

Not Sure (Recommend For Me)
```

Store the selected value explicitly.

This field should appear within the Inventory section.

---

## Business Time Zone

Label:

```text
What time zone does your business operate in?
```

Options:

```text
Africa/Nairobi

UTC

Other
```

If "Other" is selected:

Display a text field.

Store the chosen value.

---

## Discount Limits Per Role

Question:

```text
Should different staff roles have different discount limits?
```

Options:

```text
Yes

No
```

If Yes:

Display:

Owner Maximum Discount %

Manager Maximum Discount %

Sales Staff Maximum Discount %

Validate:

- Minimum 0
- Maximum 100

---

## VAT Exemptions

Question:

```text
Do some products qualify for VAT exemption?
```

Options:

```text
Yes

No

Not Sure
```

If Yes:

Display:

```text
Describe the VAT-exempt products or categories.
```

Textarea.

---

## VAT Rates

Question:

```text
What VAT rate(s) apply to your business?
```

Options:

```text
16%

0%

Mixed Rates

Not Sure
```

If Mixed Rates:

Display explanatory textarea.

---

# TASK 3 – QUESTIONNAIRE VERSIONING VALIDATION

Review questionnaire versioning implementation.

Verify:

- Inventory POS V1 remains intact.
- Existing exports still work.
- Existing submissions still load.
- Existing PDFs remain unaffected.

Add automated tests if missing.

---

# TASK 4 – DRAFT SAVING

Implement questionnaire draft saving.

Goal:

Prevent users from losing work if:

- Browser refreshes
- Tab closes accidentally
- Internet drops temporarily

---

## Minimum Requirements

Automatically save progress during completion.

Store locally in browser storage.

Allow:

```text
Resume Previous Draft
```

on revisit.

Allow:

```text
Discard Draft
```

option.

---

## Requirements

Do not automatically create database submissions.

Drafts should remain separate from final submissions.

Draft saving must work without requiring authentication.

---

# TASK 5 – ANTI-SPAM PROTECTION

Implement lightweight anti-spam protection.

Do NOT use reCAPTCHA or external services.

Implement:

### Honeypot Field

Create an invisible field.

If populated:

Reject submission.

Log attempt.

---

### Submission Rate Limiting

Prevent repeated rapid submissions.

Example:

Maximum:

```text
5 submissions per hour per client session
```

Configurable via settings.

---

### Duplicate Submission Protection

Prevent accidental double-click submissions.

Verify existing protection still works.

---

# TASK 6 – SECURITY VERIFICATION

Re-run security checks for:

- HTML injection
- File uploads
- Export generation
- Session handling
- Draft storage

Document findings.

---

# TASK 7 – TESTING

Execute:

- Unit Tests
- Integration Tests
- UI Tests
- End-to-End Tests

All tests must pass.

Add tests for:

- Questionnaire Version 2
- Draft Save
- Draft Resume
- Draft Discard
- Honeypot Rejection
- Rate Limiting
- VAT Questions
- Costing Method Question

Produce test summary.

---

# TASK 8 – DEPLOYMENT READINESS REASSESSMENT

Generate a new report:

```text
docs/review/DEPLOYMENT_READINESS_V2.md
```

Include:

---

## Architecture Score

---

## Security Score

---

## Maintainability Score

---

## Scalability Score

---

## Test Coverage Score

---

## Documentation Score

---

## Overall Score

Out of 100.

---

# TASK 9 – FINAL REVIEW

At completion provide:

### Files Added

### Files Modified

### New Question Count

### New Tests Added

### Total Tests Passing

### Remaining Risks

Classify:

- Critical
- High
- Medium
- Low

---

# SUCCESS CRITERIA

The sprint is successful only if:

✅ Inventory POS V2 exists

✅ Version 1 remains compatible

✅ Draft save/resume works

✅ Spam protection works

✅ New tests pass

✅ Existing tests pass

✅ Deployment readiness score improves

✅ No architecture regressions occur

Produce a detailed implementation summary and updated readiness assessment when complete.