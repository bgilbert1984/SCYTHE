package main

import (
	"encoding/json"
	"fmt"
	"math"
	"strconv"
)

// scalarText renders a decoded JSON scalar as the text of an Entity value.
//
// encoding/json decodes every number into a float64, and fmt prints a float64 with %v in scientific
// notation once its exponent reaches the number of significant digits it needs: a Suricata flow_id such as
// 1434371364201120 became "1.43437136420112e+15", and any byte count of 1,000,000 or more became
// "1.234567e+06". The number is the same, but it can no longer be compared as text with the Eve log or
// parsed as an integer. An integer-valued float64 is therefore written as the integer it is. Anything that
// is not an integer keeps the previous %v form, so no other value changes.
//
// This is exact: Eve integers are well below 2^53 (Suricata clears the low bits of flow_id so that it
// survives a double), and the shortest float64 representation of such an integer is the integer itself.
func scalarText(value interface{}) string {
	switch number := value.(type) {
	case float64:
		if number == math.Trunc(number) && math.Abs(number) < 1e21 {
			if number == 0 {
				return "0" // also normalises a negative zero
			}
			return strconv.FormatFloat(number, 'f', -1, 64)
		}
	case json.Number:
		return number.String()
	}
	return fmt.Sprintf("%v", value)
}
