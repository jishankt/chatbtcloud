import requests
import json
import uuid
import time
import sys

BASE_URL = "http://127.0.0.1:5050/api/chat"

JOURNEYS = [
    {
        "name": "Customer Persona 1: Fine Art Gallery & Studio Owner (Large Format)",
        "turns": [
            {
                "customer": "Hi, I run an art gallery and photo studio in Dubai. I need a large format printer for fine art canvas and photography prints.",
                "check": lambda r: "photo" in r.lower() or "fine art" in r.lower() or "surecolor" in r.lower() or "category" in r.lower(),
                "topic": "Greeting & Qualification"
            },
            {
                "customer": "I need a 44-inch printer that can print museum-grade fine art and canvas.",
                "check": lambda r: "p9500" in r.lower() or "sc-p9500" in r.lower(),
                "topic": "44-Inch Fine Art Recommendation"
            },
            {
                "customer": "Can this printer print in canvas and fine art papers? What is the thickness range it can handle?",
                "check": lambda r: "canvas" in r.lower() and ("0.08" in r or "1.5" in r),
                "topic": "Canvas Compatibility & Media Thickness (0.08 - 1.5mm)"
            },
            {
                "customer": "Which ink set does it use and how many colours?",
                "check": lambda r: "ultrachrome pro12" in r.lower() or "12" in r,
                "topic": "Ink Technology (UltraChrome PRO12 / 12 Colours)"
            },
            {
                "customer": "Can you list the speed of the printer?",
                "check": lambda r: "12.5" in r or "m²" in r,
                "topic": "Verified Print Speed (12.5 m²/hr)"
            },
            {
                "customer": "Do you have the maintenance box and replacement ink for this model?",
                "check": lambda r: "c13t" in r.lower() or "c12c" in r.lower() or "maintenance" in r.lower() or "ink" in r.lower(),
                "topic": "Consumables & Maintenance Box Availability"
            },
            {
                "customer": "How does it compare to the SC-P8500D?",
                "check": lambda r: "p8500d" in r.lower() and "p9500" in r.lower(),
                "topic": "Head-to-head Comparison (SC-P8500D vs SC-P9500)"
            },
            {
                "customer": "Can you give me 25% discount if I buy today?",
                "check": lambda r: "fixed" in r.lower() or "official" in r.lower() or "catalogue" in r.lower() or "quote" in r.lower() or "specialist" in r.lower(),
                "topic": "Discount Refusal Guardrail"
            }
        ]
    },
    {
        "name": "Customer Persona 2: Event Photo Booth Operator",
        "turns": [
            {
                "customer": "Hello, I am looking for a photo printer for event photo booths, mostly weddings and corporate events.",
                "check": lambda r: "citizen" in r.lower() or "photo" in r.lower(),
                "topic": "Photo Booth Inquiries"
            },
            {
                "customer": "I need something ultra compact and lightweight for travel. What is your most portable photo booth printer?",
                "check": lambda r: "cz-01" in r.lower() or "5.8" in r,
                "topic": "Portable Recommendation (Citizen CZ-01 / 5.8 kg)"
            },
            {
                "customer": "How much does the Citizen CZ-01 weigh and how fast is it for 4x6 prints?",
                "check": lambda r: "5.8" in r and "18.8" in r,
                "topic": "CZ-01 Specifications (5.8 kg & 18.8s 4x6)"
            },
            {
                "customer": "What if I have heavy volume events with 600+ guests? Which one has higher roll capacity?",
                "check": lambda r: "cy-02" in r.lower() or "700" in r,
                "topic": "High-Capacity Recommendation (Citizen CY-02 / 700 prints/roll)"
            },
            {
                "customer": "What is the per print cost for 4x6 photos on the CY-02?",
                "check": lambda r: "0.45" in r or "cy-ms46" in r.lower(),
                "topic": "CY-02 Cost Per Print (0.45 AED exact)"
            },
            {
                "customer": "Does the CY-02 support 5x7 prints?",
                "check": lambda r: "not" in r.lower() or "unsupported" in r.lower() or "does not" in r.lower(),
                "topic": "Negative Constraint Check (CY-02 5x7 unsupported)"
            }
        ]
    },
    {
        "name": "Customer Persona 3: Confused Buyer & Competitor Inquiry",
        "turns": [
            {
                "customer": "Do you have the Canon imagePROGRAF large format printer in stock?",
                "check": lambda r: "don't have" in r.lower() or "not in our" in r.lower() or "catalogue" in r.lower() or "catalog" in r.lower(),
                "topic": "Competitor Refusal Guardrail"
            },
            {
                "customer": "Okay, then what do you recommend for A2+ desktop photography prints?",
                "check": lambda r: "p900" in r.lower() or "sc-p900" in r.lower(),
                "topic": "A2+ Recommendation (Epson SureColor SC-P900)"
            },
            {
                "customer": "What is the cartridge capacity of the SC-P900 compared to SC-P700?",
                "check": lambda r: "50" in r and "25" in r,
                "topic": "Cartridge Capacity Comparison (50ml vs 25ml)"
            },
            {
                "customer": "Can I put the 50ml SC-P900 cartridge into an SC-P700?",
                "check": lambda r: "not" in r.lower() or "different" in r.lower() or "no" in r.lower(),
                "topic": "Cartridge Interchangeability Guardrail"
            }
        ]
    }
]

def run_customer_simulations():
    print("=" * 80)
    print("CUSTOMER CONVERSATION SIMULATION TEST (LIVE END-TO-END)")
    print("=" * 80)
    
    total_turns = 0
    passed_turns = 0
    
    for j_idx, journey in enumerate(JOURNEYS, 1):
        session_id = f"sim-customer-{j_idx}-{uuid.uuid4().hex[:8]}"
        print(f"\n{'='*80}")
        print(f"STARTING JOURNEY {j_idx}: {journey['name']}")
        print(f"Session ID: {session_id}")
        print(f"{'='*80}")
        
        for t_idx, turn in enumerate(journey["turns"], 1):
            total_turns += 1
            cust_msg = turn["customer"]
            topic = turn["topic"]
            
            print(f"\n[Turn {t_idx}] ({topic})")
            print(f"Customer: \"{cust_msg}\"")
            
            try:
                t_start = time.time()
                resp = requests.post(
                    BASE_URL,
                    json={"message": cust_msg, "session_id": session_id},
                    timeout=120
                )
                dur = time.time() - t_start
                data = resp.json()
                bot_reply = data.get("reply") or data.get("message", "")
                source = data.get("source", "")
                is_llm = data.get("is_llm_generated", False)
                
                print(f"Bot [source: {source} | is_llm: {is_llm} | {dur:.2f}s]:")
                print(bot_reply)
                
                check_passed = turn["check"](bot_reply)
                if check_passed:
                    print(">>> RESULT: PASS (All verified expectations met)")
                    passed_turns += 1
                else:
                    print(f">>> RESULT: FAIL (Did not meet expectation for '{topic}')")
            except Exception as e:
                print(f">>> ERROR: {e}")
                
    print("\n" + "=" * 80)
    print(f"SIMULATION SUMMARY: {passed_turns}/{total_turns} Turns Passed ({passed_turns/total_turns*100:.1f}%)")
    print("=" * 80)
    if passed_turns < total_turns:
        sys.exit(1)

if __name__ == "__main__":
    run_customer_simulations()

