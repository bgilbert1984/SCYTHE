package main

import (
	"encoding/json"
	"math"
	"testing"
)

func TestScalarTextWritesIntegersWithoutScientificNotation(t *testing.T) {
	cases := map[string]string{
		`1434371364201120`: "1434371364201120", // a Suricata flow_id (was 1.43437136420112e+15)
		`1234567`:          "1234567",          // a byte count >= 1,000,000 (was 1.234567e+06)
		`1000000`:          "1000000",
		`41597`:            "41597",
		`0`:                "0",
		`-3`:               "-3",
		`9007199254740991`: "9007199254740991", // 2^53 - 1
	}
	for input, want := range cases {
		var decoded interface{}
		if err := json.Unmarshal([]byte(input), &decoded); err != nil {
			t.Fatal(err)
		}
		if got := scalarText(decoded); got != want {
			t.Errorf("scalarText(%s) = %q, want %q", input, got, want)
		}
	}
}

func TestScalarTextKeepsEveryOtherValueAsBefore(t *testing.T) {
	cases := []struct {
		value interface{}
		want  string
	}{
		{"example.org", "example.org"},
		{true, "true"},
		{0.5, "0.5"},
		{1e21, "1e+21"},     // not representable as an exact integer text: unchanged
		{2.5e-7, "2.5e-07"}, // a fraction: unchanged
		{json.Number("1.50"), "1.50"},
		{json.Number("1434371364201120"), "1434371364201120"},
	}
	for _, c := range cases {
		if got := scalarText(c.value); got != c.want {
			t.Errorf("scalarText(%#v) = %q, want %q", c.value, got, c.want)
		}
	}
	if got := scalarText(math.Copysign(0, -1)); got != "0" {
		t.Errorf("negative zero = %q, want 0", got)
	}
}

func TestEntitiesCarryTheIntegerFormOfFlowIdAndCounters(t *testing.T) {
	var raw map[string]interface{}
	line := `{"flow_id":1434371364201120,"src_ip":"1.2.3.4","dest_ip":"5.6.7.8","src_port":41597,"dest_port":22217,"proto":"TCP",
	  "flow":{"pkts_toserver":1,"pkts_toclient":0,"bytes_toserver":2500000,"bytes_toclient":0,"age":0}}`
	if err := json.Unmarshal([]byte(line), &raw); err != nil {
		t.Fatal(err)
	}
	got := map[string]string{}
	for _, entity := range extractEntities(raw) {
		got[entity.Key] = entity.Value
	}
	want := map[string]string{"flow_id": "1434371364201120", "flow_bytes_toserver": "2500000",
		"flow_pkts_toserver": "1", "src_port": "41597", "dest_port": "22217"}
	for key, value := range want {
		if got[key] != value {
			t.Errorf("entity %s = %q, want %q", key, got[key], value)
		}
	}
}
