import 'dart:async';
import 'dart:convert';

import 'package:flet/flet.dart';
import 'package:flutter/foundation.dart';
import 'package:in_app_purchase/in_app_purchase.dart';
import 'package:in_app_purchase_android/in_app_purchase_android.dart';

/// Płatności Google Play dla Pythona: metody `dostepne`, `produkty`, `kup`, `posiadane`,
/// `przywroc` i zdarzenie `zakup` (JSON: produkt, stan, komunikat). Każdy zakup jest
/// potwierdzany tutaj — niepotwierdzony Sklep Play zwraca kupującemu po trzech dniach.
class PlatnosciPlayService extends FletService {
  PlatnosciPlayService({required super.control});

  StreamSubscription<List<PurchaseDetails>>? _subskrypcja;
  final Map<String, ProductDetails> _produkty = {};

  @override
  void init() {
    super.init();
    debugPrint("PlatnosciPlay(${control.id}).init");
    control.addInvokeMethodListener(_invokeMethod);
    // Strumień od pierwszej chwili: zakup dokończony po zamknięciu aplikacji przychodzi
    // właśnie nim, zaraz po starcie.
    _subskrypcja = InAppPurchase.instance.purchaseStream.listen(
      _poZmianieZakupow,
      onError: (Object blad) {
        _zglos("", "blad", blad.toString());
      },
    );
  }

  void _zglos(String produkt, String stan, String komunikat) {
    control.triggerEvent(
        "zakup",
        jsonEncode(
            {"produkt": produkt, "stan": stan, "komunikat": komunikat}));
  }

  String _stan(PurchaseStatus status) {
    if (status == PurchaseStatus.purchased) return "kupione";
    if (status == PurchaseStatus.restored) return "przywrocone";
    if (status == PurchaseStatus.pending) return "oczekuje";
    if (status == PurchaseStatus.canceled) return "anulowane";
    return "blad";
  }

  Future<void> _potwierdz(PurchaseDetails zakup) async {
    if (!zakup.pendingCompletePurchase) return;
    try {
      await InAppPurchase.instance.completePurchase(zakup);
    } catch (e) {
      debugPrint("PlatnosciPlay.completePurchase: $e");
    }
  }

  Future<void> _poZmianieZakupow(List<PurchaseDetails> zakupy) async {
    for (final zakup in zakupy) {
      // Oczekującego (np. płatność gotówką w kiosku) nie wolno jeszcze potwierdzić.
      if (zakup.status != PurchaseStatus.pending) {
        await _potwierdz(zakup);
      }
      _zglos(zakup.productID, _stan(zakup.status), zakup.error?.message ?? "");
    }
  }

  Set<String> _identyfikatory(dynamic args) {
    final lista = args?["id"];
    if (lista is List) {
      return lista.map((e) => e.toString()).toSet();
    }
    return <String>{};
  }

  Future<Map<String, dynamic>> _wczytajProdukty(
      Set<String> identyfikatory) async {
    final odpowiedz =
        await InAppPurchase.instance.queryProductDetails(identyfikatory);
    for (final produkt in odpowiedz.productDetails) {
      _produkty[produkt.id] = produkt;
    }
    return {
      "produkty": odpowiedz.productDetails
          .map((p) => {
                "id": p.id,
                "tytul": p.title,
                "opis": p.description,
                "cena": p.price,
                "waluta": p.currencyCode,
              })
          .toList(),
      "brak": odpowiedz.notFoundIDs,
      "blad": odpowiedz.error?.message ?? "",
    };
  }

  Future<Map<String, dynamic>> _posiadane() async {
    final dodatek = InAppPurchase.instance
        .getPlatformAddition<InAppPurchaseAndroidPlatformAddition>();
    final odpowiedz = await dodatek.queryPastPurchases();
    final kupione = <String>[];
    final oczekujace = <String>[];
    for (final zakup in odpowiedz.pastPurchases) {
      if (zakup.status == PurchaseStatus.pending) {
        oczekujace.add(zakup.productID);
      } else if (zakup.status == PurchaseStatus.purchased ||
          zakup.status == PurchaseStatus.restored) {
        kupione.add(zakup.productID);
        await _potwierdz(zakup);
      }
    }
    return {
      "ok": odpowiedz.error == null,
      "produkty": kupione,
      "oczekujace": oczekujace,
      "blad": odpowiedz.error?.message ?? "",
    };
  }

  Future<dynamic> _invokeMethod(String name, dynamic args) async {
    debugPrint("PlatnosciPlay.$name($args)");
    switch (name) {
      case "dostepne":
        return await InAppPurchase.instance.isAvailable();

      case "produkty":
        return jsonEncode(await _wczytajProdukty(_identyfikatory(args)));

      case "kup":
        final String id = (args?["id"] ?? "").toString();
        var produkt = _produkty[id];
        if (produkt == null) {
          await _wczytajProdukty({id});
          produkt = _produkty[id];
        }
        if (produkt == null) {
          throw Exception("Sklep Play nie zna produktu „$id”.");
        }
        return await InAppPurchase.instance
            .buyNonConsumable(purchaseParam: PurchaseParam(productDetails: produkt));

      case "posiadane":
        return jsonEncode(await _posiadane());

      case "przywroc":
        await InAppPurchase.instance.restorePurchases();
        return null;

      default:
        throw Exception("Unknown PlatnosciPlay method: $name");
    }
  }

  @override
  void dispose() {
    debugPrint("PlatnosciPlay(${control.id}).dispose()");
    _subskrypcja?.cancel();
    control.removeInvokeMethodListener(_invokeMethod);
    super.dispose();
  }
}
