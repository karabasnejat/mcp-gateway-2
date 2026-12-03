// Kredi yönetimi servisi (Credit Platform ekibi). TChannel üzerinden Thrift konuşur.
// AutoCrawler bu dosyayı "IDL registry"den okur ve her metodu bir MCP aracına çevirir.

namespace py akbank.credit

enum RiskBand {
  LOW = 1,
  MEDIUM = 2,
  HIGH = 3
}

enum LoanStatus {
  ACTIVE = 1,
  CLOSED = 2,
  OVERDUE = 3
}

enum ProductType {
  CONSUMER = 1,
  MORTGAGE = 2,
  AUTO = 3,
  CREDIT_CARD = 4
}

/** Amount in minor units (kuruş) with ISO 4217 currency. */
struct Money {
  1: required i64 amountMinor,
  2: required string currency
}

struct CreditRecord {
  1: required string loanId,
  2: required ProductType product,
  3: required Money principal,
  4: required Money outstanding,
  5: required LoanStatus status,
  6: required string openedAt,
  7: optional i32 daysPastDue
}

struct CreditHistory {
  1: required string customerId,
  2: required string customerName,
  3: required list<CreditRecord> records,
  4: required Money totalOutstanding,
  5: required i32 monthsCovered
}

struct CreditScore {
  1: required string customerId,
  2: required i32 score,
  3: required RiskBand band,
  4: required string bureau,
  5: required string updatedAt
}

struct LoanList {
  1: required string customerId,
  2: required list<CreditRecord> loans,
  3: required i32 total
}

struct LoanApplication {
  1: required string applicationId,
  2: required string customerId,
  3: required Money amount,
  4: required i32 termMonths,
  5: required string status
}

exception NotFound {
  1: required string message
}

exception InvalidRequest {
  1: required string message
}

service CreditService {
  /**
   * Returns the credit history of a customer: every loan with principal, outstanding balance,
   * status and days past due. Use months to limit how far back to look.
   */
  CreditHistory getCreditHistory(
    /** Required. Customer number, e.g. C001. */
    1: required string customerId,
    /** How many months back (default 36). */
    2: optional i32 months
  ) throws (1: NotFound notFound)

  /** Returns the latest bureau credit score and risk band of a customer. */
  CreditScore getCreditScore(1: required string customerId) throws (1: NotFound notFound)

  /** Lists the loans of a customer, optionally filtered by status. */
  LoanList listLoans(
    1: required string customerId,
    2: optional LoanStatus status
  ) throws (1: NotFound notFound)

  /** Creates a new loan application for the customer. This changes data. */
  LoanApplication submitLoanApplication(
    1: required string customerId,
    2: required Money amount,
    3: required i32 termMonths
  ) throws (1: NotFound notFound, 2: InvalidRequest invalid)
}
