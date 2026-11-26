package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Word completion for the glasses chat input («сло» → «сложение»). Built-in dictionary of Russian
 * school math / physics / general words, then words learned from the user's questions and Claude's
 * answers (by frequency). Matching is case-insensitive and treats ё as е. Pure Java: the Android layer
 * (GlassesService) persists {@link #export()} and restores it with {@link #importText(String)}.
 *
 * Threading: not thread-safe; the glasses-UI thread owns it.
 */
final class WordSuggest {
    static final int MAX = 5, MIN_PREFIX = 2, MIN_LEARN = 4, MAX_WORD = 20, CAP = 500;

    /** Most useful first: this order is the suggestion order. */
    static final String[] DICT = {
        // tasks and questions
        "сколько", "найти", "найдите", "решить", "решите", "вычислить", "вычислите", "упростить", "упростите",
        "доказать", "докажите", "чему", "равно", "равен", "равна", "будет", "почему", "объясни", "объясните",
        "сравнить", "построить", "постройте", "определить", "определите", "записать", "запишите", "выразить",
        "разложить", "сократить", "сократите", "преобразовать", "проверить", "показать", "перевести",
        // arithmetic and algebra
        "сложение", "вычитание", "умножение", "деление", "сумма", "разность", "произведение", "частное",
        "слагаемое", "множитель", "делитель", "кратное", "остаток", "уравнение", "уравнения", "неравенство",
        "неравенства", "система", "систему", "функция", "функции", "производная", "производную", "интеграл",
        "первообразная", "логарифм", "логарифма", "синус", "косинус", "тангенс", "котангенс", "арксинус",
        "арккосинус", "арктангенс", "корень", "корни", "корня", "квадратный", "степень", "степени", "показатель",
        "основание", "дробь", "дроби", "числитель", "знаменатель", "процент", "процента", "процентов",
        "пропорция", "отношение", "выражение", "выражения", "значение", "переменная", "неизвестное",
        "коэффициент", "дискриминант", "многочлен", "одночлен", "модуль", "число", "числа", "чисел",
        "натуральное", "целое", "рациональное", "иррациональное", "действительное", "отрицательное",
        "положительное", "четное", "нечетное", "простое", "составное", "среднее", "арифметическое",
        "геометрическая", "прогрессия", "прогрессии", "последовательность", "предел", "минимум", "максимум",
        "экстремум", "возрастает", "убывает", "промежуток", "интервал", "область", "определения", "решение",
        "решения", "ответ", "задача", "задачи", "пример", "вероятность", "вероятности", "событие", "случайное",
        "комбинаторика", "перестановки", "сочетания", "факториал", "матрица", "определитель",
        // geometry
        "треугольник", "треугольника", "прямоугольный", "равнобедренный", "равносторонний", "квадрат",
        "квадрата", "прямоугольник", "параллелограмм", "ромб", "трапеция", "трапеции", "многоугольник",
        "окружность", "окружности", "круг", "радиус", "радиуса", "диаметр", "хорда", "касательная", "дуга",
        "площадь", "площади", "периметр", "объём", "объёма", "угол", "угла", "углы", "градус", "градусов",
        "радиан", "биссектриса", "медиана", "высота", "высоту", "катет", "катеты", "гипотенуза", "сторона",
        "стороны", "основание", "вершина", "вершины", "диагональ", "диагонали", "пирамида", "пирамиды",
        "призма", "призмы", "куб", "куба", "параллелепипед", "цилиндр", "цилиндра", "конус", "конуса", "шар",
        "сфера", "тетраэдр", "сечение", "сечения", "плоскость", "плоскости", "прямая", "прямой", "прямые",
        "отрезок", "отрезка", "луч", "точка", "точки", "середина", "вектор", "вектора", "векторы", "координата",
        "координаты", "ось", "абсцисса", "ордината", "график", "графика", "парабола", "гипербола", "прямая",
        "параллельны", "перпендикуляр", "перпендикулярны", "подобие", "подобны", "теорема", "пифагора",
        "синусов", "косинусов", "симметрия", "расстояние", "проекция", "ребро", "ребра", "грань", "грани",
        "апофема", "образующая", "развертка",
        // physics
        "скорость", "скорости", "время", "путь", "расстояние", "масса", "массы", "сила", "силы", "тяжести",
        "трения", "упругости", "ускорение", "ускорения", "энергия", "энергии", "кинетическая", "потенциальная",
        "работа", "мощность", "давление", "давления", "плотность", "объем", "температура", "температуры",
        "теплота", "количество", "теплоемкость", "напряжение", "напряжения", "ток", "тока", "сила", "сопротивление",
        "сопротивления", "заряд", "заряда", "электрический", "магнитный", "поле", "индукция", "частота",
        "период", "колебания", "волна", "длина", "волны", "импульс", "момент", "закон", "закона", "ньютона",
        "ома", "архимеда", "движение", "равномерное", "равноускоренное", "свободное", "падение", "высоте",
        "луч", "линза", "фокус", "преломление", "отражение", "атом", "ядро", "электрон", "протон", "нейтрон",
        // chemistry, general
        "реакция", "реакции", "уравнение", "формула", "формулу", "вещество", "вещества", "моль", "молярная",
        "концентрация", "раствор", "кислота", "основание", "соль", "оксид", "валентность", "химия", "физика",
        "алгебра", "геометрия", "математика", "информатика", "история", "биология", "география", "литература",
        "русский", "английский", "язык", "перевод", "слово", "предложение", "текст", "правило", "определение",
        "пожалуйста", "спасибо", "если", "когда", "который", "которая", "которое", "между", "через", "после",
        "перед", "больше", "меньше", "каждый", "всего", "сначала", "потом", "известно", "дано", "условие",
    };

    /** Normalized learned word → [display form, count]; insertion order breaks frequency ties. */
    private final LinkedHashMap<String, Learned> learned = new LinkedHashMap<>();
    private static final Set<String> DICT_KEYS = new HashSet<>();
    static {
        for (String w : DICT) DICT_KEYS.add(norm(w));
    }

    private static final class Learned {
        final String word;
        int count;
        Learned(String word, int count) { this.word = word; this.count = count; }
    }

    /** Lower case, ё → е. */
    static String norm(String s) {
        return s.toLowerCase(Locale.ROOT).replace('ё', 'е');
    }

    /** The unfinished word at the end of text: its trailing letters ("" when it ends with a non-letter). */
    static String prefix(String text) {
        if (text == null) return "";
        int i = text.length();
        while (i > 0 && Character.isLetter(text.charAt(i - 1))) i--;
        return text.substring(i);
    }

    /**
     * Up to max full words starting with prefix (fewer than {@link #MIN_PREFIX} letters, or not only
     * letters: none). Dictionary order first, then learned words by frequency; never the prefix itself.
     */
    List<String> complete(String prefix, int max) {
        List<String> out = new ArrayList<>();
        if (prefix == null || prefix.length() < MIN_PREFIX || max <= 0) return out;
        for (int i = 0; i < prefix.length(); i++) if (!Character.isLetter(prefix.charAt(i))) return out;
        String p = norm(prefix);
        Set<String> seen = new HashSet<>();
        for (String w : DICT) {
            String k = norm(w);
            if (k.length() > p.length() && k.startsWith(p) && seen.add(k)) {
                out.add(w);
                if (out.size() >= max) return out;
            }
        }
        List<Map.Entry<String, Learned>> byCount = new ArrayList<>(learned.entrySet());
        byCount.sort((a, b) -> Integer.compare(b.getValue().count, a.getValue().count));   // stable: ties keep insertion order
        for (Map.Entry<String, Learned> e : byCount) {
            String k = e.getKey();
            if (k.length() > p.length() && k.startsWith(p) && seen.add(k)) {
                out.add(e.getValue().word);
                if (out.size() >= max) break;
            }
        }
        return out;
    }

    /** Counts every word of {@link #MIN_LEARN}..{@link #MAX_WORD} letters in text that is not in the dictionary. */
    void learn(String text) {
        if (text == null) return;
        int n = text.length(), i = 0;
        while (i < n) {
            if (!Character.isLetter(text.charAt(i))) { i++; continue; }
            int s = i;
            while (i < n && Character.isLetter(text.charAt(i))) i++;
            add(text.substring(s, i), 1);
        }
    }

    private void add(String word, int count) {
        if (word.length() < MIN_LEARN || word.length() > MAX_WORD || count <= 0) return;
        String k = norm(word);
        if (DICT_KEYS.contains(k)) return;
        Learned l = learned.get(k);
        if (l != null) { l.count += count; return; }
        if (learned.size() >= CAP) evict();
        learned.put(k, new Learned(word.toLowerCase(Locale.ROOT), count));
    }

    /** Drops the least frequent learned word (the oldest among equals). */
    private void evict() {
        String worst = null;
        int min = Integer.MAX_VALUE;
        for (Map.Entry<String, Learned> e : learned.entrySet())
            if (e.getValue().count < min) { min = e.getValue().count; worst = e.getKey(); }
        if (worst != null) learned.remove(worst);
    }

    int learnedCount() { return learned.size(); }

    /** Learned words as "word\tcount" lines, for SharedPreferences. */
    String export() {
        StringBuilder sb = new StringBuilder();
        for (Learned l : learned.values()) sb.append(l.word).append('\t').append(l.count).append('\n');
        return sb.toString();
    }

    /** Adds the words of an {@link #export()} string; malformed lines are skipped. */
    void importText(String s) {
        if (s == null) return;
        for (String line : s.split("\n")) {
            int tab = line.indexOf('\t');
            if (tab <= 0) continue;
            String w = line.substring(0, tab);
            int c;
            try { c = Integer.parseInt(line.substring(tab + 1).trim()); } catch (NumberFormatException e) { continue; }
            boolean letters = true;
            for (int i = 0; i < w.length(); i++) if (!Character.isLetter(w.charAt(i))) { letters = false; break; }
            if (letters) add(w, c);
        }
    }
}
