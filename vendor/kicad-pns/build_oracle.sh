#!/bin/bash
# Build de la librairie oracle PNS (KiCad, GPL) pour comparaison bit-exact.
set -e
cd "$(dirname "$0")"
CXX=${CXX:-g++}
FLAGS="-std=c++20 -O2 -fPIC -DUSINGZ -include shim/force.h -I shim -I include -I . -I router"
CORE="pns_algo_base pns_arc pns_diff_pair pns_hole pns_item pns_itemset pns_line pns_node pns_optimizer pns_shove pns_sizes_settings pns_routing_settings pns_via pns_helpers pns_utils pns_index pns_solid time_limit pns_walkaround pns_topology pns_line_placer pns_mouse_trail_tracer pns_diff_pair_placer pns_meander pns_meander_placer pns_dragger"
KIMATH=$(ls src/geometry/*.cpp src/math/*.cpp src/*.cpp 2>/dev/null | grep -v poisson_disk)
CLIPPER=$(ls include/clipper2/Clipper2Lib/src/*.cpp 2>/dev/null)
mkdir -p build/obj
OBJS=""
for f in $CORE; do
  o=build/obj/$f.o
  [ -f "$o" ] && [ "$o" -nt "router/$f.cpp" ] || $CXX $FLAGS -c router/$f.cpp -o $o
  OBJS="$OBJS $o"
done
for f in $KIMATH $CLIPPER; do
  o=build/obj/$(basename $f .cpp)_$(echo $f | md5sum | cut -c1-6).o
  [ -f "$o" ] || $CXX $FLAGS -c $f -o $o
  OBJS="$OBJS $o"
done
$CXX $FLAGS -c oracle/pns_oracle_main.cpp -o build/obj/pns_oracle_main.o
$CXX $FLAGS -c oracle/pns_logger_stub.cpp -o build/obj/pns_logger_stub.o
OBJS="$OBJS build/obj/pns_logger_stub.o"
ar rcs build/libpns_oracle.a $OBJS
$CXX $FLAGS build/obj/pns_oracle_main.o build/libpns_oracle.a -o build/pns_oracle
echo "build/pns_oracle OK"
# Librairie partagée (ABI C) pour pcbc : engine="kicad"
$CXX $FLAGS -shared -fPIC build/obj/pns_oracle_main.o build/libpns_oracle.a -o build/libpns_oracle.so
echo "build/libpns_oracle.so OK"
# Selftest unitaire oracle (appelle les fonctions vendor directement)
$CXX $FLAGS -c oracle/pns_selftest.cpp -o build/obj/pns_selftest.o
$CXX $FLAGS build/obj/pns_selftest.o $(echo $OBJS | tr ' ' '\n' | grep -v pns_oracle_main | tr '\n' ' ') build/libpns_oracle.a -o build/pns_selftest 2>/dev/null || $CXX $FLAGS build/obj/pns_selftest.o build/obj/pns_logger_stub.o $(ls build/obj/*.o | grep -v -e pns_oracle_main -e pns_selftest | tr '\n' ' ') -o build/pns_selftest
echo "build/pns_selftest OK"
