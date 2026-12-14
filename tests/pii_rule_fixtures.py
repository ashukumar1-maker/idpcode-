"""Inline fake fixtures per registry rule. Every value is synthetic; none belongs to a real person, card or bank.
pos = (line, raw value the rule must report); neg = lines that must produce no match for that rule."""

FIXTURES = {
    "payment_card": {
        "pos": [("Please charge Visa 4111 1111 1111 1111 today", "4111 1111 1111 1111"),
                ("Card number: 5555-5555-5555-4444", "5555-5555-5555-4444"),
                ("amex 3782 822463 10005 on file", "3782 822463 10005"),
                ("4222222222222 expires soon", "4222222222222")],
        "neg": ["Card 4111 1111 1111 1112", "Ref 41111111111111111111 end", "Total 4111111111111111.50",
                "number 411111111111", "AB4111111111111111"],
    },
    "routing_number": {
        "pos": [("Routing number 123456780", "123456780"), ("ABA: 102030402 for wires", "102030402")],
        "neg": ["Routing number 123456789", "Value 1234567801 here", "Total 123456780.25", "ID A123456780"],
    },
    "iban": {
        "pos": [("IBAN GB82WEST12345698765432 for payment", "GB82WEST12345698765432"),
                ("IBAN: DE89 3704 0044 0532 0130 00.", "DE89 3704 0044 0532 0130 00")],
        "neg": ["IBAN GB82WEST12345698765433", "IBAN GB82WEST1234569876543", "code XX82WEST12345698765432"],
    },
    "ssn_tax_id": {
        "pos": [("SSN 321-54-9876 on file", "321-54-9876"), ("EIN 12-3456789", "12-3456789"),
                ("Tax ID: 321549876", "321549876"), ("ITIN 912-70-1234", "912-70-1234")],
        "neg": ["Number 000-12-3456", "Number 666-12-3456", "Number 912-34-5678", "Date 12-31-2025",
                "Number 07-1234567", "Value 321549876 only", "Call 212-555-0123", "Number 321-00-9876",
                "Number 321-54-0000"],
    },
    "email": {
        "pos": [("Contact jane.doe@example.test today", "jane.doe@example.test"),
                ("mail support+tag@mail.example.test.", "support+tag@mail.example.test")],
        "neg": ["write to a@b", "handle @example.com", "name @ example.test", "user@@example.test"],
    },
    "phone": {
        "pos": [("Call (212) 555-0123 now", "(212) 555-0123"), ("tel 212-555-0123", "212-555-0123"),
                ("fax 212.555.0123", "212.555.0123"), ("Phone: +1 212 555 0123", "+1 212 555 0123"),
                ("Mobile 2125550123", "2125550123")],
        "neg": ["Call 055-555-0123", "Call 155-555-0123", "Value 2125550123", "Run 122125550123 x",
                "Total 1234.56", "Call 212-155-0123"],
    },
    "account_number": {
        "pos": [("Account Number: 123456789012", "123456789012"), ("Acct 00123456", "00123456"),
                ("A/C 987654321", "987654321"), ("Account: XXXX6789", "XXXX6789"),
                ("Account no 1234 5678 9012", "1234 5678 9012")],
        "neg": ["Number 123456789012", "Accounting 123456789", "123456789 Account", "Account 123456789012345678",
                "Account balance 1234567.89", "Account 12345"],
    },
    "bank_loan_number": {
        "pos": [("Loan No: 4400123456", "4400123456"), ("Reference Number: AB1234567", "AB1234567"),
                ("Ref: 99887766", "99887766")],
        "neg": ["Value 4400123456", "Loan Number: Pending", "Ref 123", "4400123456 Loan", "Loan 12345678901234567890123"],
    },
    "date_of_birth": {
        "pos": [("DOB: 01/31/1985", "01/31/1985"), ("Date of Birth 1985-01-31", "1985-01-31"),
                ("Born Mar 5, 1971", "Mar 5, 1971"), ("Birth Date: 12-31-1999", "12-31-1999")],
        "neg": ["Statement 01/31/1985", "DOB: 02/30/1990", "DOB 13/45/1990", "DOB: 12/31/1899", "Born in March"],
    },
    "drivers_license": {
        "pos": [("Driver's License: D1234567", "D1234567"), ("DL No X12345678", "X12345678"),
                ("DLN: 9876543210", "9876543210")],
        "neg": ["Licence D1234567", "Driver License Number", "DL No 12", "Driver's License: D12345678901234567"],
    },
    "passport": {
        "pos": [("Passport No: A1234567", "A1234567"), ("Passport 123456789", "123456789")],
        "neg": ["Number A1234567", "Passport Number", "Passport 12", "Passport 12345678901"],
    },
    "postal_code": {
        "pos": [("San Francisco, CA 94105", "94105"), ("ZIP: 94105-1234", "94105-1234"),
                ("Postal Code 10001", "10001")],
        "neg": ["Total 94105", "Amount 12345.67", "Account 123456", "CA 941055", "Items 12345"],
    },
    "street_address": {
        "pos": [("Mail to 123 Main Street today", "123 Main Street"), ("4567 Oak Ave Apt 12", "4567 Oak Ave Apt 12"),
                ("89 N Elm Blvd.", "89 N Elm Blvd.")],
        "neg": ["12 items shipped", "Total 2025 Day", "Main Street", "page 3 of 5"],
    },
    "person_name": {
        "pos": [("Customer Name: John Smith", "John Smith"), ("Borrower: Mary Ann Jones", "Mary Ann Jones"),
                ("Account Holder: Jane Q. Public", "Jane Q. Public"), ("Cardholder Name Alex Doe", "Alex Doe")],
        "neg": ["John Smith", "Name: pending review", "Name: 12345", "Borrower: SMITH", "Customer Name:",
                "Statement for John Smith"],
    },
}
