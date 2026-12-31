.PHONY: serve test plan route front-check clean-db

serve:
	python3 -m chillslot serve --port 8420

test:
	pytest

plan:
	python3 -m chillslot plan --campus northwood_msp --protocol folfox --raynauds --oxaliplatin

route:
	python3 -m chillslot route --campus northwood_msp --origin orig_surface --destination infusion_wing

front-check:
	python3 -m chillslot front-check --campus northwood_msp --scenario front_early_90

clean-db:
	rm -f data/chillslot.db data/chillslot.db-wal data/chillslot.db-shm
