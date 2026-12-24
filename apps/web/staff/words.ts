
export const LANGUAGE: Record<string, string> = {'hi-IN': 'हिन्दी', 'en-IN': 'English', hi: 'हिन्दी', en: 'English'}

// Why a caller was passed to staff, as one member of staff would tell another.
const WHY: Record<string, string> = {'Caller requested staff': 'Asked for a person', 'Urgency or distress': 'Said something that sounds urgent',
  'Patient verification failed': 'We could not confirm who they are', 'Patient verification needs staff assistance': 'We could not confirm who they are',
  'Patient verification requested': 'Needs staff to confirm who they are', 'Patient identity correction': 'The name on the record was wrong',
  'Existing patient record lookup requested': 'Needs their patient record found', 'Patient record review requested': 'Needs their patient record found',
  'Safety screening unavailable': 'We could not check whether it was urgent', 'Clinical question for staff': 'Has a medical question',
  'Audio check unanswered': 'The line went quiet', 'Unclear response to audio check': 'The line was unclear', 'Repeated unclear speech': 'The line was unclear',
  'Needs staff assistance': 'Needs a person', 'Booking for someone else needs permission': 'Check they may book for this patient'}

// 1 possible emergency, 2 needs prompt attention, 3 health question, 4 routine request (services/api/urgency.py).
export const levelOf = (item: {urgency: string, level?: number}) => item.level ?? (item.urgency === 'Urgent' ? 1 : item.urgency === 'Needs review' ? 2 : 4)
export const whyStaff = (reason: string) => WHY[reason] ?? reason
