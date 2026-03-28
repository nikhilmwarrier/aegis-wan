class HysteresisEngine:
    def __init__(self, initial_active_link, delta_threshold=1.5, sustained_ticks=3):
        self.active_link = initial_active_link
        
        # How much better the new link needs to be to justify a switch
        self.delta_threshold = delta_threshold 
        
        # How many consecutive API cycles it must stay better
        self.sustained_ticks = sustained_ticks 
        
        # Internal state tracking
        self.candidate_link = None
        self.consecutive_ticks = 0

    def evaluate(self, current_predictions):
        """
        Takes a dictionary of predictions and decides if a physical route switch is needed.
        Example input: {"5G": 8.5, "Satellite": 7.0}
        """
        # Find the link with the highest predicted score
        best_link = max(current_predictions, key=current_predictions.get)
        best_score = current_predictions[best_link]
        active_score = current_predictions[self.active_link]

        # Scenario 1: The active link is still the best. Reset counters and do nothing.
        if best_link == self.active_link:
            self.consecutive_ticks = 0
            self.candidate_link = None
            return None # None means "Do not change routing"

        # Scenario 2: Another link is better. Check if it beats the Delta threshold.
        if (best_score - active_score) >= self.delta_threshold:
            
            # Is this the same alternative link we were looking at last time?
            if self.candidate_link == best_link:
                self.consecutive_ticks += 1
            else:
                # New candidate emerged. Start counting.
                self.candidate_link = best_link
                self.consecutive_ticks = 1

            # Check if it has been better for long enough (The Time Rule)
            if self.consecutive_ticks >= self.sustained_ticks:
                print(f">>> HYSTERESIS THRESHOLD MET: Switching from {self.active_link} to {best_link}")
                
                # Execute the switch logically in our state
                self.active_link = best_link
                
                # Reset counters
                self.consecutive_ticks = 0
                self.candidate_link = None
                
                # Return the new link so your script knows to call the Cisco API
                return best_link 
        else:
            # It is better, but not better *enough* to justify the TCP disruption. Reset.
            self.consecutive_ticks = 0
            self.candidate_link = None

        return None
